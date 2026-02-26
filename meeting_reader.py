import os
import torch
from collections import Counter
from openai import OpenAI
try:
    from google import genai as google_genai_sdk
except Exception:
    google_genai_sdk = None

try:
    import google.generativeai as google_generativeai
except Exception:
    google_generativeai = None
from transformers import pipeline
from mongo_handler import MongoDBHandler
from dotenv import load_dotenv

load_dotenv()

class MeetingReader:
    def __init__(self, db_handler: MongoDBHandler, settings):
        """
        Initialize MeetingReader with an existing MongoDBHandler instance.
        :param db_handler: Instance of MongoDBHandler to interact with the database.
        """
        self.settings = settings
        self.db_handler = db_handler
        self.summarizer_model_id = self.settings.get("summarizer_model_id")

        device = self.settings.get("device")
        if device == 'auto':
            device = torch.device("cuda:0" if torch.cuda.is_available() else "cpu")

        # Determine if we're using a ChatGPT-like model
        self.use_chatgpt = self.summarizer_model_id and "gpt" in self.summarizer_model_id.lower()
        self.use_gemini = self.summarizer_model_id and "gemini" in self.summarizer_model_id.lower()
        self.use_google_genai_client = False
        self.gemini_model_candidates = []

        if self.use_chatgpt:
            # Create the OpenAI client
            api_key = os.getenv("OPENAI_API_KEY")
            self.client = OpenAI(api_key=api_key)
        elif self.use_gemini:
            api_key = os.getenv("GEMINI_API_KEY")
            configured_model = self.summarizer_model_id or "models/gemini-2.5-flash"
            self.gemini_model_candidates = [
                configured_model,
                "models/gemini-2.5-flash",
                "models/gemini-2.0-flash",
                "models/gemini-2.0-flash-lite",
            ]
            if google_genai_sdk is not None:
                self.gemini_client = google_genai_sdk.Client(api_key=api_key)
                self.use_google_genai_client = True
            elif google_generativeai is not None:
                google_generativeai.configure(api_key=api_key)
            else:
                raise ImportError(
                    "No compatible Gemini SDK found. Install google-genai or google-generativeai."
                )
        else:
            # Use Hugging Face pipeline
            self.summarizer = pipeline("summarization", model=self.summarizer_model_id, device=device)
            self.client = None

    def _extract_title(self, summary_text):
        lines = summary_text.split('\n')
        meeting_title = lines[0].strip() if lines else "Untitled Meeting"
        meeting_title = meeting_title.replace("Meeting Title: ", "").strip()
        meeting_title = meeting_title.replace("Title:", "").strip()
        if not meeting_title:
            return "Meeting Summary"
        return meeting_title

    def _build_fallback_summary(self, meeting, sorted_transcripts):
        attendees = meeting.get("attendees", [])
        attendee_names = [a.get("name", "Unknown") for a in attendees]
        attendee_text = ", ".join(attendee_names) if attendee_names else "Unknown"

        transcript_count = len(sorted_transcripts)
        speaker_counter = Counter()
        recent_points = []

        for transcript in sorted_transcripts:
            speaker = transcript.get("user", "Unknown")
            speaker_counter[speaker] += 1
            text = (transcript.get("transcription") or "").strip()
            if text:
                recent_points.append(f"- {speaker}: {text}")

        top_speakers = ", ".join(
            [f"{name} ({count})" for name, count in speaker_counter.most_common(3)]
        ) or "No speaker data"

        last_points = recent_points[-8:] if recent_points else ["- No transcript content captured."]

        summary_text = (
            "Meeting Summary (Fallback)\n"
            f"Participants: {attendee_text}\n"
            f"Transcript entries: {transcript_count}\n"
            f"Top speakers: {top_speakers}\n\n"
            "Captured points:\n"
            + "\n".join(last_points)
        )

        return "Meeting Summary", summary_text

    def _generate_gemini_summary(self, chat_prompt):
        last_error = None
        for candidate in dict.fromkeys(self.gemini_model_candidates):
            if not candidate:
                continue
            try:
                if self.use_google_genai_client:
                    response = self.gemini_client.models.generate_content(
                        model=candidate,
                        contents=chat_prompt
                    )
                    summary_text = (response.text or "").strip()
                else:
                    model = google_generativeai.GenerativeModel(candidate)
                    response = model.generate_content(chat_prompt)
                    summary_text = (response.text or "").strip()

                if summary_text:
                    if candidate != self.summarizer_model_id:
                        print(f"Gemini model fallback succeeded with: {candidate}")
                    self.summarizer_model_id = candidate
                    return summary_text
            except Exception as error:
                last_error = error

        raise last_error if last_error else RuntimeError("Gemini summarization failed")

    def read_meeting_transcripts(self, meeting_id):
        """
        Reads a meeting from the database and lists its transcripts ordered by timestamp,
        then summarizes the meeting and updates the database with the summary and meeting title.
        """
        # Fetch the meeting document
        meeting = self.db_handler.read_entry("meetings", {"meeting_id": meeting_id})

        if not meeting:
            print(f"No meeting found with ID: {meeting_id}")
            return

        # Extract and sort transcriptions by timestamp
        transcripts = meeting.get("transcriptions", [])
        sorted_transcripts = sorted(transcripts, key=lambda t: t["timestamp"])

        # Display the transcripts
        meeting_transcripts = ""
        for transcript in sorted_transcripts:
            user = transcript["user"]
            transcription = transcript["transcription"]
            meeting_transcripts += f"{user}: \"{transcription}\"\n"

        summary_text = "No summary available for this meeting."
        meeting_title = "Meeting Summary"

        if not sorted_transcripts:
            meeting_title, summary_text = self._build_fallback_summary(meeting, sorted_transcripts)
            self.db_handler.update_entry(
                "meetings",
                {"meeting_id": meeting_id},
                {"$set": {"meeting_title": meeting_title, "summary": summary_text}}
            )
            return summary_text

        # Summarize using the appropriate method
        if (self.use_chatgpt or self.use_gemini):
            
            chat_prompt = (
                "You are given transcripts from a meeting.\n\n"
                "Dont make any information up or assume anything. Only summarize the existing transcripts.\n\n"
                "Generate the response in the language that was spoken in the meeting. So if the transcripts are in german, sumamrize in germand and create a german title. If the languag is englisch, do everything in english and so on. \n\n"
                "1. Invent a brief, fitting meeting title that captures the overall theme or purpose of the meeting.\n"
                "2. Summarize the key points, decisions, and action items from the transcripts.\n\n"
                "3. Create a to-do list of action items that need to be completed after the meeting.\n\n"
                "The first line of your response should be the newly created meeting title.\n\n"
                f"Transcripts:\n{meeting_transcripts}"
            )

            try:
                if self.use_chatgpt and self.client is not None:
                    response = self.client.chat.completions.create(
                        messages=[
                            {"role": "system", "content": "You are a helpful assistant that summarizes meeting transcripts."},
                            {"role": "user", "content": chat_prompt}
                        ],
                        model=self.summarizer_model_id,
                        max_tokens=300,
                        temperature=0.7,
                    )
                    summary_text = response.choices[0].message.content.strip()
                elif self.use_gemini:
                    summary_text = self._generate_gemini_summary(chat_prompt)

                if not summary_text:
                    raise ValueError("Empty summary returned by remote model")

                meeting_title = self._extract_title(summary_text)
            except Exception as error:
                print(f"Remote summarization failed, using fallback summary: {error}")
                meeting_title, summary_text = self._build_fallback_summary(meeting, sorted_transcripts)

            self.db_handler.update_entry(
                "meetings",
                {"meeting_id": meeting_id},
                {"$set": {"meeting_title": meeting_title, "summary": summary_text}}
            )

        else:
            # Use the Hugging Face summarizer pipeline
            try:
                summary = self.summarizer(meeting_transcripts, max_length=130, min_length=30, do_sample=False)
                if summary and len(summary) > 0:
                    summary_text = summary[0]['summary_text']
                meeting_title = self._extract_title(summary_text)
            except Exception as error:
                print(f"Local summarization failed, using fallback summary: {error}")
                meeting_title, summary_text = self._build_fallback_summary(meeting, sorted_transcripts)

            self.db_handler.update_entry(
                "meetings",
                {"meeting_id": meeting_id},
                {"$set": {"meeting_title": meeting_title, "summary": summary_text}}
            )

        return summary_text
