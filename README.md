# PR Guardian

**PR Guardian** is a locally run code-review and GitHub repository assistant. It combines a React interface with a Python FastAPI backend to inspect source code, report potential bugs and security issues, calculate a code-quality score, and help review and push a selected file to GitHub.

> The project currently configures its local AI review engine to use Ollama with `qwen2.5-coder:7b`. It also includes Python AST-based checks and ESLint-based JavaScript analysis.

## Features

- User registration and login with password hashing and JWT-based sessions.
- Manual code review from the Dashboard.
- Python static checks for selected risky patterns, including hardcoded credentials, `eval`/`exec`, unsafe `pickle` loading, `subprocess` calls using `shell=True`, disabled TLS verification, and syntax errors.
- AI-assisted review through a local Ollama model. Findings are checked against source evidence before being returned.
- JavaScript/JSX lint analysis through ESLint.
- Review results with severity, category, source line, explanation, suggestion, and a quality score.
- Saved review history for the signed-in account.
- GitHub OAuth connection, repository and branch selection, and repository file retrieval.
- Repository-wide review and a separate selected-file review-before-push workflow.
- Push a reviewed file to an existing branch or create a new branch and push the file.

## Technology stack

| Area | Technology |
|---|---|
| Frontend | React, Vite, JavaScript, CSS |
| Backend | Python, FastAPI |
| Authentication | JWT, password hashing |
| Database | SQLAlchemy; SQLite by default |
| GitHub integration | GitHub OAuth and GitHub REST API |
| Local AI review | Ollama, `qwen2.5-coder:7b` |
| JavaScript analysis | ESLint |
| Python analysis | Python AST |

## Application workflow

1. **Start the local services.** Run the FastAPI backend, the Vite frontend, and Ollama with the configured model available.
2. **Create an account or log in.** The backend authenticates the user and the frontend stores the access token in browser local storage.
3. **Choose a review path.**
   - On **Dashboard**, load the sample or paste code into the editor and select **Review Code**.
   - On **Repository Review**, connect GitHub, choose a repository and branch, and retrieve its files.
4. **Inspect the results.** Review the summary, quality score, findings, severity, category, line number, evidence, and suggested fix.
5. **Make changes.** For repository work, select a file, edit its content in the editor, or create a new file.
6. **Review before pushing.** The selected-file push workflow reviews the current editor content first. If the review is incomplete, it stops. If the score is below 100, it asks the user to edit and review again or explicitly choose **Push anyway**. A score of 100 allows the workflow to proceed with the push.
7. **Push one file.** Choose an existing destination branch or create a new branch, provide a commit message, and push the selected file.
8. **Return to Review History** to reopen saved manual code reviews.

**Important:** A repository-wide review and a selected-file push review are different actions. The push workflow sends only the currently selected file; it does not push every file from the repository pull.

## Dashboard: buttons and controls

| Button / control | What it does |
|---|---|
| **Log in** | Signs in with an existing account. |
| **Create account** | Opens/submits the account registration flow. |
| **Dashboard** | Opens the manual code-review workspace. |
| **Repository Review** | Opens GitHub repository review and file-management tools. |
| **Review History** | Lists saved reviews for the signed-in account; selecting an item opens its saved code and results in the Dashboard. |
| **Settings** | Opens the settings page. |
| **Load Sample** | Replaces the editor content with the built-in demonstration code and clears the displayed result/error. |
| **Clear** | Empties the editor and clears the displayed result/error. |
| **Review Code** | Sends the editor content to the backend for analysis and saves the resulting review to the account's history. It is disabled when the editor is empty or a review is running. |
| **Go to Dashboard** | Navigates back to the Dashboard from the history view. |
| **Check Backend Connection** | Calls the backend health endpoint and updates the connection status. |
| **Log out** | Ends the current frontend session and returns to authentication. |
| **Dismiss** | Closes the current error or success message. |

## Repository Review: buttons and controls

| Button / control | What it does |
|---|---|
| **Connect GitHub** | Starts GitHub OAuth authorization so the app can access the authorized account/repositories. |
| **Disconnect** | After confirmation, removes the app's stored GitHub connection and clears the current repository workspace. |
| **Refresh repositories** (refresh icon) | Reloads the repository list from GitHub. |
| **Repository selector** | Chooses the GitHub repository to work with. |
| **Branch selector** | Chooses the branch to retrieve or review. |
| **Pull Repository Files** | Retrieves supported files from the selected repository and branch into the workspace. |
| **File search** | Filters the pulled-file list by file path. |
| **File list item** | Selects a file to view or edit. Selecting another file clears stale review/push state for the previous selection. |
| **Create new file** | Opens the new-file path entry. |
| **Create file** | Adds a new, empty file at the supplied relative path to the local editor list; it is not uploaded until the push workflow succeeds. |
| **Changes pending / No local changes** | Status indicator for whether the selected file has unsaved editor changes. It is not a save-to-GitHub button. |
| **Existing branch / new branch selector** | Chooses whether the selected file should be committed to an existing branch or to a newly created branch. |
| **Destination branch** | Selects the existing branch to receive the file, when that option is chosen. |
| **New branch name** | Names the branch to create from the selected base branch, when that option is chosen. |
| **Commit message** | Sets the Git commit message for the push. |
| **Review and push only this file to …** | Reviews the current selected file content. If review is complete and the score is 100, it pushes that file. If the score is lower, it presents the findings and waits for an explicit decision. |
| **Review, create branch and push this file** | Runs the same selected-file review flow, then creates the requested branch and pushes only that file if permitted by the review flow. |
| **Edit file and review again** | Clears the pending override state so the file can be edited and reviewed again. |
| **Push anyway** | After a confirmation prompt, pushes the exact file content that was reviewed, even though the score was below 100 or unavailable. If the file has changed since that review, the app requires a new review instead. |
| **Review Entire Repository** | Runs a repository-wide review of the selected branch and displays findings grouped by file. This action does not itself push changes. |
| **Severity cards** | Filter findings by severity (critical, high, medium, or low); selecting the active severity again returns to all severities. |
| **Category selector** | Filters findings by category. |
| **Reset filters** | Clears severity and category filters. |
| **File group heading** | Expands or collapses the findings for that file. |
| **Dismiss** | Closes the current error or success message. |

## Local setup

### Prerequisites

- Python 3.10 or newer (the supplied virtual environment was created for Python 3.10; use a compatible Python version).
- Node.js and npm.
- Ollama installed and running locally.
- GitHub OAuth app credentials if you want to use GitHub integration.

### 1. Clone the repository

```bash
git clone https://github.com/<YOUR_USERNAME>/pr-guardian.git
cd pr-guardian
```

### 2. Configure the backend environment

Create `backend/.env` locally. Do not commit this file.

The application reads these settings:

```dotenv
SECRET_KEY=replace-with-a-long-random-secret
ACCESS_TOKEN_EXPIRE_MINUTES=60
DATABASE_URL=sqlite:///./pr_guardian.db

GITHUB_CLIENT_ID=your-github-oauth-client-id
GITHUB_CLIENT_SECRET=your-github-oauth-client-secret
GITHUB_CALLBACK_URL=http://localhost:8000/github/callback
GITHUB_TOKEN_ENCRYPTION_KEY=generate-a-fernet-key
FRONTEND_URL=http://localhost:5173
```

Start the backend from the `backend` directory:

```bash
uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

API health check: `http://127.0.0.1:8000/health`  
Interactive API documentation: `http://127.0.0.1:8000/docs`

### 3. Set up Ollama

Start Ollama and download the model configured in `backend/reviewer.py`:

```bash
ollama pull qwen2.5-coder:7b
```

The backend currently calls Ollama at `http://localhost:11434/api/chat`. Ensure that address is reachable from the backend environment.

### 4. Start the frontend

Open another terminal:

```bash
cd frontend
npm install
npm run dev
```

Open the local Vite URL shown in the terminal (normally `http://localhost:5173`).

The frontend currently uses `http://127.0.0.1:8000` as its API URL. If you deploy the app or run the backend elsewhere, configure the frontend API URL and backend CORS origins for that environment.

## GitHub OAuth setup

1. Create a GitHub OAuth App in your GitHub developer settings.
2. Set its callback URL to the callback endpoint configured by this backend.
3. Add the OAuth client ID and client secret to your local `backend/.env`.
4. Restart the backend and use **Connect GitHub** in Repository Review.
5. Authorize the requested permissions in GitHub.

Only connect accounts and repositories you are authorized to access. Review the OAuth scopes and the GitHub permissions requested by the implementation before using this with sensitive or production repositories.

**OUTPUT:**

<img width="1917" height="965" alt="Screenshot 2026-12-01 220559" src="https://github.com/user-attachments/assets/fe281979-f492-4a24-98d9-76634094a325" />

<img width="1917" height="965" alt="Screenshot 2026-12-01 220625" src="https://github.com/user-attachments/assets/f7c800cf-eba1-428d-9602-e91267d78824" />

<img width="1917" height="972" alt="Screenshot 2026-12-01 220759" src="https://github.com/user-attachments/assets/2bed2b97-c1b2-4fc4-91b9-0968458c9a31" />

<img width="1917" height="973" alt="Screenshot 2026-12-01 220819" src="https://github.com/user-attachments/assets/caa09e3e-4d1b-4fd7-b139-d657c4f8940b" />

<img width="1915" height="967" alt="Screenshot 2026-12-01 220850" src="https://github.com/user-attachments/assets/5c5ae3dd-57af-4e7d-a04d-c3c9a9a0a06e" />

<img width="1916" height="970" alt="Screenshot 2026-12-01 220914" src="https://github.com/user-attachments/assets/a2cc3251-779d-49f6-8fed-9cb8422190c2" />

<img width="1917" height="972" alt="Screenshot 2026-12-01 220931" src="https://github.com/user-attachments/assets/0d797d2e-c1d3-4a96-b5e6-f1d8d3a6b971" />

<img width="1917" height="970" alt="Screenshot 2026-12-01 221217" src="https://github.com/user-attachments/assets/a5c596c6-6fdc-424f-b9c7-17d7a3e140f4" />

<img width="1917" height="967" alt="Screenshot 2026-12-01 221234" src="https://github.com/user-attachments/assets/23fd40e6-1fe5-45df-8979-b3ea015a9bda" />

PULLING AND PUSHING A FILE INTO THE MAIN BRANCH OR ANY OTHER BRANCH:

<img width="1917" height="742" alt="Screenshot 2026-12-01 221349" src="https://github.com/user-attachments/assets/38f5370d-b058-4c1e-acd5-b5a9ea542ac0" />

<img width="1917" height="957" alt="Screenshot 2026-12-01 221403" src="https://github.com/user-attachments/assets/53746d5c-44d4-46df-aaaa-e8ad284a5ec4" />

<img width="1538" height="672" alt="Screenshot 2026-12-01 221440" src="https://github.com/user-attachments/assets/fd6994d0-1a80-4dd8-a12e-e3d9e6961cdb" />

<img width="1632" height="558" alt="Screenshot 2026-12-01 221558" src="https://github.com/user-attachments/assets/a98ca9a9-5a44-4d27-ac78-f3f7a99993a8" />

<img width="1670" height="718" alt="Screenshot 2026-12-01 221629" src="https://github.com/user-attachments/assets/b55a92f7-5cab-45b2-8d5a-f53019c2f041" />

<img width="1915" height="966" alt="Screenshot 2026-12-01 221646" src="https://github.com/user-attachments/assets/8fa15b6b-092d-471b-acda-092d8a38cdda" />

<img width="1635" height="732" alt="Screenshot 2026-12-01 221702" src="https://github.com/user-attachments/assets/40a1d549-ae83-4e07-a891-ea41ad52ce65" />

REVIEWING WHOLE REPOSITORY:

<img width="1917" height="967" alt="image" src="https://github.com/user-attachments/assets/13ae442a-444b-4f26-b1cd-4abe798a8995" />

<img width="1917" height="962" alt="image" src="https://github.com/user-attachments/assets/9263e09e-5e9a-4ec8-aa3e-196ad2c62ade" />

<img width="1917" height="967" alt="image" src="https://github.com/user-attachments/assets/6b5e5d66-5d03-41b0-9ba2-6e76cfedb81a" />
