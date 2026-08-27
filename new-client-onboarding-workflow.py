import base64
import os
from datetime import datetime, timedelta
from email.mime.text import MIMEText
from pathlib import Path

from dotenv import load_dotenv
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

load_dotenv()

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive",
    "https://www.googleapis.com/auth/documents",
    "https://www.googleapis.com/auth/calendar",
    "https://www.googleapis.com/auth/gmail.send",
]

CREDENTIALS_FILE = "credentials.json"
TOKEN_FILE = Path("token.json")

SPREADSHEET_ID = os.environ["CLIENTS_SPREADSHEET_ID"]
CLIENTS_ROOT_FOLDER_ID = os.environ["CLIENTS_ROOT_FOLDER_ID"]
SENDER_EMAIL = os.environ["SENDER_EMAIL"]


def get_credentials():
    creds = None
    if TOKEN_FILE.exists():
        creds = Credentials.from_authorized_user_file(TOKEN_FILE, SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file(CREDENTIALS_FILE, SCOPES)
            creds = flow.run_local_server(port=0)
        TOKEN_FILE.write_text(creds.to_json())

    return creds


def add_client_to_sheet(sheets_service, client):
    row = [
        [
            client["name"],
            client["email"],
            client["company"],
            datetime.now().strftime("%Y-%m-%d"),
            "Onboarding Started",
        ]
    ]
    sheets_service.spreadsheets().values().append(
        spreadsheetId=SPREADSHEET_ID,
        range="Clients!A:E",
        valueInputOption="USER_ENTERED",
        body={"values": row},
    ).execute()


def create_client_folder(drive_service, client):
    metadata = {
        "name": client["name"],
        "mimeType": "application/vnd.google-apps.folder",
        "parents": [CLIENTS_ROOT_FOLDER_ID],
    }
    folder = drive_service.files().create(body=metadata, fields="id").execute()
    return folder["id"]


def build_welcome_document_text(client):
    return (
        f"Welcome, {client['name']}!\n\n"
        f"We're excited to start working with {client['company']}. "
        "Here's what to expect over the next two weeks:\n\n"
        "1. Kickoff call to align on goals and timeline.\n"
        "2. Access to your shared project folder.\n"
        "3. A dedicated point of contact for any questions.\n\n"
        "Welcome aboard!"
    )


def create_welcome_document(docs_service, drive_service, client, folder_id):
    document = docs_service.documents().create(
        body={"title": f"{client['name']} - Welcome Packet"}
    ).execute()
    document_id = document["documentId"]

    docs_service.documents().batchUpdate(
        documentId=document_id,
        body={
            "requests": [
                {
                    "insertText": {
                        "location": {"index": 1},
                        "text": build_welcome_document_text(client),
                    }
                }
            ]
        },
    ).execute()

    drive_service.files().update(
        fileId=document_id,
        addParents=folder_id,
        fields="id, parents",
    ).execute()

    return document_id


def build_kickoff_event(client):
    start_time = (datetime.now() + timedelta(days=2)).replace(
        hour=10, minute=0, second=0, microsecond=0
    )
    end_time = start_time + timedelta(minutes=30)

    return {
        "summary": f"Kickoff Call - {client['company']}",
        "description": f"Onboarding kickoff call with {client['name']}.",
        "start": {"dateTime": start_time.isoformat(), "timeZone": "America/New_York"},
        "end": {"dateTime": end_time.isoformat(), "timeZone": "America/New_York"},
        "attendees": [{"email": client["email"]}],
    }


def create_kickoff_event(calendar_service, client):
    event_body = build_kickoff_event(client)
    event = calendar_service.events().insert(
        calendarId="primary", body=event_body, sendUpdates="all"
    ).execute()
    return event["id"]


def build_confirmation_email(client):
    message = MIMEText(
        f"Hi {client['name']},\n\n"
        "Welcome to the team! Your onboarding is officially underway. "
        "You'll receive a calendar invite shortly for our kickoff call, and a welcome "
        "packet has been shared with you in your project folder.\n\n"
        "Looking forward to working together.\n"
    )
    message["to"] = client["email"]
    message["from"] = SENDER_EMAIL
    message["subject"] = f"Welcome, {client['name']}! Your onboarding has started"

    raw_bytes = base64.urlsafe_b64encode(message.as_bytes())
    return {"raw": raw_bytes.decode()}


def send_confirmation_email(gmail_service, client):
    email_body = build_confirmation_email(client)
    gmail_service.users().messages().send(userId="me", body=email_body).execute()


def onboard_client(client):
    creds = get_credentials()

    sheets_service = build("sheets", "v4", credentials=creds)
    drive_service = build("drive", "v3", credentials=creds)
    docs_service = build("docs", "v1", credentials=creds)
    calendar_service = build("calendar", "v3", credentials=creds)
    gmail_service = build("gmail", "v1", credentials=creds)

    print(f"Onboarding {client['name']}...")

    add_client_to_sheet(sheets_service, client)
    print("Added to Clients spreadsheet.")

    folder_id = create_client_folder(drive_service, client)
    print(f"Created Drive folder ({folder_id}).")

    create_welcome_document(docs_service, drive_service, client, folder_id)
    print("Uploaded welcome document.")

    create_kickoff_event(calendar_service, client)
    print("Scheduled kickoff call.")

    send_confirmation_email(gmail_service, client)
    print("Sent confirmation email.")

    print(f"Onboarding complete for {client['name']}.")


if __name__ == "__main__":
    new_client = {
        "name": "Dana Whitfield",
        "email": "dana@brightlanemarketing.com",
        "company": "Brightlane Marketing",
    }
    onboard_client(new_client)
