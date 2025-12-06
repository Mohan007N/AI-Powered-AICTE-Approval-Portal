# AICTE Document Verification Portal (Flask Backend)

## Features
- User submits details and uploads files
- Officials log in (official@gmail.com / 123456) and view all submissions and uploaded files
- Approve button for each submission; when clicked, user status is updated to 'approved'
- SQLite database for clean, simple storage
- Static file serving for uploads

## Setup Instructions
1. Install dependencies:
   ```bash
   pip install flask
   ```
2. Run the backend:
   ```bash
   python app.py
   ```
3. Endpoints:
   - `/submit` (POST): User submission and file upload
   - `/official/login` (POST): Official login
   - `/official/submissions` (GET): View all submissions and files
   - `/official/approve/<user_id>` (POST): Approve user
   - `/uploads/<filename>` (GET): Serve uploaded files

## Notes
- Official login: email `official@gmail.com`, password `123456`
- Uploaded files are stored in the `uploads` folder
- Database file: `database.db`

Integrate frontend forms and official dashboard with these endpoints for a complete workflow.
 
 ## To start backend server
 Run these Commands
  1. cd "c:\Users\mohan\OneDrive\Desktop\AICTE (CCP)\New folder (2)";

  2. python -u app.py
