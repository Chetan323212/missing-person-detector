# Missing Person Detector

Real-time missing person identification system built with **Flask**, **Flask-SocketIO**, and **DeepFace**. The platform lets admins manage missing-person case reports and runs live facial recognition against a camera feed, sending an instant email alert the moment a match is found.

🔗 **Live demo:** [missing-person-detector.onrender.com](https://missing-person-detector.onrender.com)

---

## Overview

The system is split into two cooperating pieces:

- **Web app (`app.py`)** — a Flask + Socket.IO server that hosts the Admin and User dashboards, stores case data, and pushes real-time updates to connected clients.
- **Detector client (`run_detector.py`)** — a standalone script that captures video frames, runs them through DeepFace for facial recognition, and reports matches back to the web app over `SERVER_URL`. For heavier inference, it can optionally offload recognition to a GPU-backed **Google Colab** notebook exposed via a Cloudflare tunnel (`COLAB_URL`), keeping the main web server lightweight.

On a match, the app sends an automatic **Gmail SMTP email alert** so a case can be actioned immediately.

## Features

- 🔍 Real-time facial recognition against reported missing-person cases (powered by DeepFace)
- 🛡️ Admin dashboard for managing cases and reviewing reports
- 👤 User dashboard for submitting reports and searching for a person
- 📧 Automatic email alerts on a confirmed match (Gmail SMTP)
- ⚡ Live updates via WebSockets (Flask-SocketIO)
- ☁️ Optional GPU offload for detection through a Google Colab tunnel
- 🚀 Production-ready deployment via Gunicorn + gevent/eventlet workers

## Tech Stack

| Layer | Technology |
|---|---|
| Backend | Python, Flask, Flask-SocketIO, Flask-CORS |
| Face Recognition | DeepFace |
| Async / Realtime | gevent, gevent-websocket, eventlet |
| Email Alerts | Gmail SMTP |
| Deployment | Gunicorn, Procfile (Render/Heroku-style) |
| Config | python-dotenv |

## Project Structure

```
missing-person-detector/
├── app.py              # Flask + Socket.IO web server (dashboards, cases, alerts)
├── run_detector.py     # Standalone facial recognition client
├── test_email.py        # Script for testing Gmail SMTP alert delivery
├── deepface/            # Face recognition module
├── templates/            # HTML templates for the web app
├── static/               # CSS, JS, and static assets
├── img/                  # Image assets
├── requirements.txt
├── package.json
├── Procfile
└── .env.example
```

## Getting Started

### Prerequisites

- Python 3.9+
- A Gmail account with an [App Password](https://support.google.com/accounts/answer/185833) for SMTP alerts

### Installation

```bash
git clone https://github.com/Chetan323212/missing-person-detector.git
cd missing-person-detector
pip install -r requirements.txt
```

### Configuration

Copy the example environment file and fill in your own values:

```bash
cp .env.example .env
```

| Variable | Description |
|---|---|
| `SECRET_KEY` | Flask session secret — change this in production |
| `ADMIN_INITIAL_PASSWORD` | Initial password for the admin account |
| `PORT` | Port the Flask app runs on (default `5000`) |
| `GMAIL_USER` | Gmail address used to send match alerts |
| `GMAIL_APP_PASSWORD` | Gmail App Password for SMTP auth |
| `SERVER_URL` | URL `run_detector.py` reports matches to (use your deployed URL in production) |
| `COLAB_URL` | Optional Cloudflare tunnel URL if offloading detection to a Colab GPU notebook |

### Running locally

Start the web app:

```bash
python app.py
```

In a separate terminal, start the detector client:

```bash
python run_detector.py
```

Visit `http://127.0.0.1:5000` to access the dashboards.

### Deployment

The included `Procfile` runs the app with Gunicorn, so it deploys as-is to platforms like Render or Heroku:

```
web: gunicorn app:app
```

## Roadmap / Ideas

- [ ] Add automated tests for the matching pipeline
- [ ] Support additional notification channels (SMS, push)
- [ ] Dockerize the app and detector client for easier deployment

## Author

**Chetan Patil**
[GitHub](https://github.com/Chetan323212) · [LinkedIn](https://linkedin.com)

## License

No license specified yet — consider adding one (e.g. MIT) if you want others to reuse this code.
