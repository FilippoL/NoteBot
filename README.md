# NoteBot
Your AI-Powered Meeting Assistant for Discord  

Welcome to NoteBot, the ultimate AI-driven note-taker for your Discord voice calls.  
Designed to streamline your conversations, NoteBot listens, transcribes, translates,   
and summarizes discussions in real time—perfect for productive meetings, gaming sessions, or casual catch-ups.

With its seamless Discord integration and advanced AI capabilities, NoteBot takes the hassle out of managing notes and lets you focus on what truly matters: the conversation.  
Whether you're working with English, Swiss German, or other supported languages, NoteBot adapts to your needs and even allows you to plug in your own transcription and summarization models.

## Getting started
1. run `python3 -m venv bot-env` or `conda create -n notebot python=3.11.5`
2. run `source bot-env/bin/activate` (or if you are on windows `bot-env\Scripts\activate.bat`) or `conda activate notebot`
3. run `pip install -r requirements.txt`
4. run `sudo apt update; sudo apt install ffmpeg`
5. create a `.env` file in the project root and paste your `DISCORD_BOT_TOKEN`, `GEMINI_API_KEY` (if using Gemini), `OPENAI_API_KEY` (if using GPT) and the mongo DB config.
6. run `python3 ./notebot.py`

## Run with Docker + GPU (recommended)

### 1) Prerequisites
- Install Docker Desktop.
- Enable WSL2 backend and GPU support in Docker Desktop settings (Windows).
- Install/update NVIDIA drivers on host.
- Verify GPU is visible to Docker:
    - `docker run --rm --gpus all nvidia/cuda:12.4.1-base-ubuntu22.04 nvidia-smi`

### 2) Create `.env`
Create a `.env` file in the project root. It is automatically loaded by Docker Compose (`env_file`) for both services.

Example:
```
DISCORD_BOT_TOKEN=your_discord_token
GEMINI_API_KEY=your_gemini_key
OPENAI_API_KEY=your_openai_key

# MongoDB (used by the app)
MONGO_DB_NAME=notebot
```

`MONGO_URI` is set automatically by `docker-compose.yml` to `mongodb://mongodb:27017` for container-to-container networking.

### 3) Start stack
- Build and run:
    - `docker compose up --build -d`
- View logs:
    - `docker compose logs -f notebot`
- Stop:
    - `docker compose down`

### 4) Notes
- `settings.json` is mounted into the container.
- `recordings` and `cache` are persisted on the host.
- `"device": "auto"` in `settings.json` will use CUDA when GPU is available.

## Settings
In the `settings.json` file you can configure your bot.
```
{
    "saveAudio": true, // should we save the audio locally? true/false
        "audioPath": "./recordings", // path where the recordings should be saved (only if saveAudio is true)
    "minimumMeetingParticipants": 2, // when do we start detecting a meeting? min amount of people in the call
    "model_id": "openai/whisper-large-v3", // base model to transcribe & translate (examples: notebotIE/whisper-large-v2-swiss-german or openai/whisper-large-v3)
    "summarizer_model_id": "gpt-3.5-turbo", // model to summarize the meeting. If gpt, OPENAI_API_KEY key must be set. If gemini, GEMINI_API_KEY must be set. But you can also use the model: facebook/bart-large-cnn
    "device": "auto", // should the model run on 'cpu', 'cuda' or 'auto' (we detect if a gpu us available)
    "useOriginalLanguage": true // should the summary be in english or the original spoken language?
}
```

## Credits and license

Fork of [Leo1212/NoteBot](https://github.com/Leo1212/NoteBot), with Docker GPU setup and runtime stability fixes added here. GPL-3.0, see `LICENSE`.
