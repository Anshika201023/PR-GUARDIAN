import os

import secrets

import hmac

import logging

import base64

import re

from analyzer import analyze_python

from javascript_analyzer import analyze_javascript

from language_detector import detect_language

from datetime import datetime, timedelta, timezone

from urllib.parse import urlencode, quote



import requests



from cryptography.fernet import Fernet, InvalidToken

from dotenv import load_dotenv



from fastapi import (

    APIRouter,

    Depends,

    HTTPException,

    Query,

)

from fastapi.responses import RedirectResponse

from pydantic import BaseModel, Field

from sqlalchemy.orm import Session



from database import get_db

from models import User, Review, GitHubConnection, GitHubOAuthState

from auth import get_current_user



from reviewer import (

    review_code,

    merge_findings,

    calculate_quality_score,

)





load_dotenv()



router = APIRouter(prefix="/github", tags=["GitHub"])



GITHUB_CLIENT_ID = os.getenv("GITHUB_CLIENT_ID")

GITHUB_CLIENT_SECRET = os.getenv("GITHUB_CLIENT_SECRET")

GITHUB_CALLBACK_URL = os.getenv("GITHUB_CALLBACK_URL")



FRONTEND_URL = os.getenv(

    "FRONTEND_URL",

    "http://localhost:5173"

)



GITHUB_AUTHORIZE_URL = "https://github.com/login/oauth/authorize"

GITHUB_TOKEN_URL = "https://github.com/login/oauth/access_token"

GITHUB_USER_URL = "https://api.github.com/user"

GITHUB_API_BASE = "https://api.github.com"



STATE_EXPIRY_MINUTES = 10



MAX_REVIEW_SIZE = 30000

MAX_REVIEW_BATCH_SIZE = 1500

MAX_FILES_PER_PULL = 40

MAX_FILE_SIZE = 100000



ALLOWED_EXTENSIONS = {

    ".py", ".js", ".jsx", ".ts", ".tsx",

    ".json", ".md", ".yml", ".yaml",

    ".toml", ".ini", ".html", ".css",

    ".sql", ".sh", ".ps1", ".txt",

    ".go", ".java", ".c", ".cpp",

    ".h", ".cs", ".rb", ".php",

    ".rs", ".swift", ".kt"

}





# --------------------------------------------------

# Request models

# --------------------------------------------------



class RepositoryReviewRequest(BaseModel):

    branch: str = Field(min_length=1, max_length=255)


class SingleFileReviewRequest(BaseModel):
    branch: str = Field(min_length=1, max_length=255)
    path: str = Field(min_length=1, max_length=500)
    content: str = Field(max_length=30000)





class PushFile(BaseModel):
    path: str = Field(min_length=1, max_length=500)
    content: str = Field(max_length=30000)


class PushChangesRequest(BaseModel):
    # existing: update the selected branch; new: create a branch from base_branch
    target: str = Field(default="new", pattern="^(existing|new)$")
    base_branch: str = Field(min_length=1, max_length=255)
    new_branch: str | None = Field(default=None, max_length=255)
    commit_message: str = Field(
        default="PR Guardian: reviewed code changes",
        min_length=1,
        max_length=200
    )
    file: PushFile



# --------------------------------------------------

# Encryption helpers

# --------------------------------------------------



def get_fernet():

    encryption_key = os.getenv("GITHUB_TOKEN_ENCRYPTION_KEY")



    if not encryption_key:

        raise RuntimeError(

            "GITHUB_TOKEN_ENCRYPTION_KEY is missing from .env"

        )



    return Fernet(encryption_key.encode())





def encrypt_token(token: str) -> str:

    return get_fernet().encrypt(

        token.encode()

    ).decode()





def decrypt_token(encrypted_token: str) -> str:

    try:

        return get_fernet().decrypt(

            encrypted_token.encode()

        ).decode()



    except (InvalidToken, ValueError):

        raise HTTPException(

            status_code=500,

            detail="Could not decrypt the GitHub token. Check your encryption key."

        )





def get_expiry_timestamp(seconds):

    if seconds is None:

        return None



    return datetime.now(timezone.utc) + timedelta(

        seconds=int(seconds)

    )





def normalize_datetime(value):

    if value is not None and value.tzinfo is None:

        return value.replace(tzinfo=timezone.utc)



    return value





# --------------------------------------------------

# OAuth helpers

# --------------------------------------------------



def redirect_to_frontend(status_value: str):

    return RedirectResponse(

        url=f"{FRONTEND_URL}/?{urlencode({'github': status_value})}",

        status_code=302

    )





def get_github_connection(current_user, db):

    connection = db.query(GitHubConnection).filter(

        GitHubConnection.user_id == current_user.id

    ).first()



    if connection is None:

        raise HTTPException(

            status_code=400,

            detail="Connect your GitHub account first."

        )



    return connection





# --------------------------------------------------

# GitHub token handling

# --------------------------------------------------



def get_valid_access_token(connection, db):

    access_token = decrypt_token(

        connection.access_token_encrypted

    )



    expires_at = normalize_datetime(

        connection.token_expires_at

    )



    # Refresh the token shortly before it expires.

    if expires_at and expires_at <= (

        datetime.now(timezone.utc) + timedelta(minutes=2)

    ):

        if not connection.refresh_token_encrypted:

            raise HTTPException(

                status_code=401,

                detail="GitHub access token expired. Disconnect and reconnect GitHub."

            )



        refresh_token = decrypt_token(

            connection.refresh_token_encrypted

        )



        try:

            response = requests.post(

                GITHUB_TOKEN_URL,

                headers={"Accept": "application/json"},

                data={

                    "client_id": GITHUB_CLIENT_ID,

                    "client_secret": GITHUB_CLIENT_SECRET,

                    "grant_type": "refresh_token",

                    "refresh_token": refresh_token

                },

                timeout=20

            )



            response.raise_for_status()

            token_data = response.json()



            new_access_token = token_data.get("access_token")



            if not new_access_token:

                raise HTTPException(

                    status_code=401,

                    detail="GitHub token refresh failed. Reconnect GitHub."

                )



            connection.access_token_encrypted = encrypt_token(

                new_access_token

            )



            new_refresh_token = token_data.get("refresh_token")



            if new_refresh_token:

                connection.refresh_token_encrypted = encrypt_token(

                    new_refresh_token

                )



            connection.token_expires_at = get_expiry_timestamp(

                token_data.get("expires_in")

            )



            connection.refresh_token_expires_at = get_expiry_timestamp(

                token_data.get("refresh_token_expires_in")

            )



            db.commit()



            access_token = new_access_token



        except requests.RequestException:

            db.rollback()

            logging.exception("GitHub token refresh request failed")



            raise HTTPException(

                status_code=502,

                detail="Could not refresh the GitHub access token."

            )



    return access_token





def github_api_request(

    method,

    endpoint,

    connection,

    db,

    params=None,

    json_data=None

):

    access_token = get_valid_access_token(

        connection,

        db

    )



    headers = {

        "Authorization": f"Bearer {access_token}",

        "Accept": "application/vnd.github+json",

        "X-GitHub-Api-Version": "2022-11-28"

    }



    try:

        response = requests.request(

            method,

            f"{GITHUB_API_BASE}{endpoint}",

            headers=headers,

            params=params,

            json=json_data,

            timeout=30

        )



        if response.status_code == 401:

            raise HTTPException(

                status_code=401,

                detail="GitHub authorization expired. Reconnect your account."

            )



        if response.status_code == 403:

            raise HTTPException(

                status_code=403,

                detail="GitHub denied this request. Check repository permissions or API rate limits."

            )



        if response.status_code == 404:

            raise HTTPException(

                status_code=404,

                detail="GitHub repository, branch, or resource was not found."

            )



        if not response.ok:

            logging.error(

                "GitHub API error %s: %s",

                response.status_code,

                response.text[:1000]

            )



            raise HTTPException(

                status_code=response.status_code,

                detail="GitHub API request failed."

            )



        if response.status_code == 204:

            return {}



        return response.json()



    except requests.RequestException:

        logging.exception("GitHub API request failed")



        raise HTTPException(

            status_code=502,

            detail="Could not communicate with GitHub."

        )





# --------------------------------------------------

# OAuth: connect

# --------------------------------------------------



@router.get("/connect")

def connect_github(

    current_user: User = Depends(get_current_user),

    db: Session = Depends(get_db)

):

    if not GITHUB_CLIENT_ID or not GITHUB_CLIENT_SECRET:

        raise HTTPException(

            status_code=500,

            detail="GitHub OAuth credentials are not configured."

        )



    if not GITHUB_CALLBACK_URL:

        raise HTTPException(

            status_code=500,

            detail="GitHub callback URL is not configured."

        )



    state_value = secrets.token_urlsafe(32)



    now = datetime.now(timezone.utc)



    expired_states = db.query(GitHubOAuthState).filter(

        GitHubOAuthState.expires_at < now

    ).all()



    for expired_state in expired_states:

        db.delete(expired_state)



    oauth_state = GitHubOAuthState(

        state=state_value,

        user_id=current_user.id,

        expires_at=now + timedelta(

            minutes=STATE_EXPIRY_MINUTES

        )

    )



    db.add(oauth_state)

    db.commit()



    params = {

        "client_id": GITHUB_CLIENT_ID,

        "redirect_uri": GITHUB_CALLBACK_URL,

        "scope": "repo",

        "state": state_value

    }



    authorization_url = (

        f"{GITHUB_AUTHORIZE_URL}?{urlencode(params)}"

    )



    return {

        "authorization_url": authorization_url

    }





# --------------------------------------------------

# OAuth: callback

# --------------------------------------------------



@router.get("/callback")

def github_callback(

    code: str = Query(...),

    state: str = Query(...),

    db: Session = Depends(get_db)

):

    if not GITHUB_CLIENT_ID or not GITHUB_CLIENT_SECRET:

        return redirect_to_frontend("configuration_error")



    oauth_state = db.query(GitHubOAuthState).filter(

        GitHubOAuthState.state == state

    ).first()



    if oauth_state is None:

        return redirect_to_frontend("invalid_state")



    if not hmac.compare_digest(oauth_state.state, state):

        db.delete(oauth_state)

        db.commit()

        return redirect_to_frontend("invalid_state")



    expires_at = normalize_datetime(

        oauth_state.expires_at

    )



    if expires_at <= datetime.now(timezone.utc):

        db.delete(oauth_state)

        db.commit()

        return redirect_to_frontend("state_expired")



    user_id = oauth_state.user_id



    # Consume the one-time state before exchanging the code.

    db.delete(oauth_state)

    db.commit()



    try:

        token_response = requests.post(

            GITHUB_TOKEN_URL,

            headers={"Accept": "application/json"},

            data={

                "client_id": GITHUB_CLIENT_ID,

                "client_secret": GITHUB_CLIENT_SECRET,

                "code": code,

                "redirect_uri": GITHUB_CALLBACK_URL,

            },

            timeout=20

        )



        token_response.raise_for_status()

        token_data = token_response.json()



        access_token = token_data.get("access_token")



        if not access_token:

            logging.error(

                "GitHub token exchange did not return an access token."

            )

            return redirect_to_frontend("token_exchange_failed")



        user_response = requests.get(

            GITHUB_USER_URL,

            headers={

                "Authorization": f"Bearer {access_token}",

                "Accept": "application/vnd.github+json",

                "X-GitHub-Api-Version": "2022-11-28"

            },

            timeout=20

        )



        user_response.raise_for_status()

        github_user = user_response.json()



        github_user_id = str(github_user["id"])

        github_login = github_user["login"]



        connection = db.query(GitHubConnection).filter(

            GitHubConnection.user_id == user_id

        ).first()



        if connection is None:

            connection = GitHubConnection(

                user_id=user_id,

                github_user_id=github_user_id,

                github_login=github_login,

                access_token_encrypted=encrypt_token(access_token)

            )

            db.add(connection)



        else:

            connection.github_user_id = github_user_id

            connection.github_login = github_login

            connection.access_token_encrypted = encrypt_token(

                access_token

            )



        refresh_token = token_data.get("refresh_token")



        connection.refresh_token_encrypted = (

            encrypt_token(refresh_token)

            if refresh_token

            else None

        )



        connection.token_type = token_data.get(

            "token_type",

            "bearer"

        )



        connection.scope = token_data.get("scope", "")



        connection.token_expires_at = get_expiry_timestamp(

            token_data.get("expires_in")

        )



        connection.refresh_token_expires_at = get_expiry_timestamp(

            token_data.get("refresh_token_expires_in")

        )



        connection.connected_at = datetime.now(timezone.utc)



        db.commit()



        return redirect_to_frontend("connected")



    except requests.RequestException:

        db.rollback()

        logging.exception("GitHub OAuth network request failed")

        return redirect_to_frontend("connection_failed")



    except Exception:

        db.rollback()

        logging.exception("GitHub OAuth callback failed")

        return redirect_to_frontend("connection_failed")





# --------------------------------------------------

# OAuth: status

# --------------------------------------------------



@router.get("/status")

def github_status(

    current_user: User = Depends(get_current_user),

    db: Session = Depends(get_db)

):

    connection = db.query(GitHubConnection).filter(

        GitHubConnection.user_id == current_user.id

    ).first()



    if connection is None:

        return {"connected": False}



    return {

        "connected": True,

        "github_username": connection.github_login,

        "github_user_id": connection.github_user_id,

        "connected_at": connection.connected_at

    }





# --------------------------------------------------

# OAuth: disconnect

# --------------------------------------------------



@router.delete("/disconnect")

def disconnect_github(

    current_user: User = Depends(get_current_user),

    db: Session = Depends(get_db)

):

    connection = db.query(GitHubConnection).filter(

        GitHubConnection.user_id == current_user.id

    ).first()



    if connection is None:

        return {

            "success": True,

            "message": "GitHub account was not connected."

        }



    db.delete(connection)

    db.commit()



    return {

        "success": True,

        "message": "GitHub account disconnected."

    }





# --------------------------------------------------

# Repository listing

# --------------------------------------------------



@router.get("/repositories")

def list_repositories(

    current_user: User = Depends(get_current_user),

    db: Session = Depends(get_db),

    page: int = Query(default=1, ge=1),

    per_page: int = Query(default=30, ge=1, le=100)

):

    connection = get_github_connection(current_user, db)



    repositories = github_api_request(

        "GET",

        "/user/repos",

        connection,

        db,

        params={

            "visibility": "all",

            "affiliation": "owner,collaborator,organization",

            "sort": "updated",

            "per_page": per_page,

            "page": page

        }

    )



    return {

        "success": True,

        "count": len(repositories),

        "repositories": [

            {

                "id": repo["id"],

                "name": repo["name"],

                "full_name": repo["full_name"],

                "description": repo.get("description"),

                "private": repo["private"],

                "default_branch": repo["default_branch"],

                "html_url": repo["html_url"],

                "updated_at": repo.get("updated_at")

            }

            for repo in repositories

        ]

    }





# --------------------------------------------------

# Repository branches

# --------------------------------------------------



@router.get("/repositories/{owner}/{repo}/branches")

def list_repository_branches(

    owner: str,

    repo: str,

    current_user: User = Depends(get_current_user),

    db: Session = Depends(get_db),

    page: int = Query(default=1, ge=1),

    per_page: int = Query(default=30, ge=1, le=100)

):

    connection = get_github_connection(current_user, db)



    endpoint = (

        f"/repos/{quote(owner, safe='')}/"

        f"{quote(repo, safe='')}/branches"

    )



    branches = github_api_request(

        "GET",

        endpoint,

        connection,

        db,

        params={

            "per_page": per_page,

            "page": page

        }

    )



    return {

        "success": True,

        "branches": [

            {

                "name": branch["name"],

                "protected": branch.get("protected", False),

                "commit_sha": branch["commit"]["sha"]

            }

            for branch in branches

        ]

    }





# --------------------------------------------------

# Pull repository source files

# --------------------------------------------------



def pull_repository_files(

    owner,

    repo,

    branch,

    connection,

    db

):

    owner_path = quote(owner, safe="")

    repo_path = quote(repo, safe="")

    branch_path = quote(branch, safe="")



    branch_data = github_api_request(

        "GET",

        f"/repos/{owner_path}/{repo_path}/branches/{branch_path}",

        connection,

        db

    )



    tree_sha = branch_data["commit"]["commit"]["tree"]["sha"]



    tree_data = github_api_request(

        "GET",

        f"/repos/{owner_path}/{repo_path}/git/trees/{tree_sha}",

        connection,

        db,

        params={"recursive": "1"}

    )



    files = []

    skipped_files = 0

    skipped_file_details = []



    for entry in tree_data.get("tree", []):

        if entry.get("type") != "blob":

            continue



        path = entry.get("path", "")

        extension = os.path.splitext(path)[1].lower()



        # Ignore unsupported file extensions.

        if extension not in ALLOWED_EXTENSIONS:

            continue



        file_size = entry.get("size", 0)



        # Skip files exceeding the individual file-size limit.

        if file_size > MAX_FILE_SIZE:

            skipped_files += 1



            skipped_file_details.append({

                "path": path,

                "reason": "File exceeds the maximum individual file size",

                "size_bytes": file_size

            })



            continue



        # Skip files after reaching the maximum file count.

        if len(files) >= MAX_FILES_PER_PULL:

            skipped_files += 1



            skipped_file_details.append({

                "path": path,

                "reason": "Maximum number of files per review reached",

                "size_bytes": file_size

            })



            continue



        blob = github_api_request(

            "GET",

            f"/repos/{owner_path}/{repo_path}/git/blobs/{entry['sha']}",

            connection,

            db

        )



        try:

            content = base64.b64decode(

                blob["content"]

            ).decode("utf-8")



        except (ValueError, UnicodeDecodeError, KeyError):

            skipped_files += 1



            skipped_file_details.append({

                "path": path,

                "reason": "File content could not be decoded as UTF-8",

                "size_bytes": file_size

            })



            continue



        files.append({

            "path": path,

            "content": content,

            "size": len(content)

        })



    # Keep the combined source for the existing pull endpoint

    # and for storing the complete repository source in review history.

    combined_code = "".join(

        f"\n\n# FILE: {file['path']}\n{file['content']}\n"

        for file in files

    )



    return {

        "files": files,

        "combined_code": combined_code,

        "skipped_files": skipped_files,

        "skipped_file_details": skipped_file_details,

        "tree_truncated": tree_data.get("truncated", False),

        "branch": branch

    }





# --------------------------------------------------

# Build review batches

# --------------------------------------------------



def build_review_batches(files):

    """

    Build smaller AI review batches.



    Large files are split at line boundaries.

    Original line numbers are preserved.

    Chunks from the same file are kept in separate batches.

    """



    batches = []

    current_batch = []

    current_size = 0



    unreviewable_files = []



    for file in files:

        path = file["path"]

        content = file["content"]



        marker = f"# FILE: {path}\n"



        available_size = (

            MAX_REVIEW_BATCH_SIZE

            - len(marker)

            - 2

        )



        if available_size <= 0:

            unreviewable_files.append({

                "path": path,

                "reason": "Filename marker exceeds the review batch size limit"

            })

            continue



        lines = content.splitlines(keepends=True)



        if not lines:

            lines = [""]



        chunks = []

        current_lines = []

        current_chunk_size = 0



        chunk_start_line = 1

        current_line_number = 1

        oversized_line = False



        for line in lines:

            line_size = len(line)



            if line_size > available_size:

                unreviewable_files.append({

                    "path": path,

                    "reason": (

                        "A single source line exceeds the maximum "

                        "review batch size and cannot be safely split"

                    ),

                    "line_number": current_line_number

                })



                oversized_line = True

                break



            if (

                current_lines

                and current_chunk_size + line_size > available_size

            ):

                chunks.append({

                    "path": path,

                    "content": "".join(current_lines),

                    "start_line": chunk_start_line

                })



                current_lines = []

                current_chunk_size = 0

                chunk_start_line = current_line_number



            current_lines.append(line)

            current_chunk_size += line_size



            current_line_number += 1



        if current_lines:

            chunks.append({

                "path": path,

                "content": "".join(current_lines),

                "start_line": chunk_start_line

            })



        if oversized_line:

            continue



        if not chunks:

            unreviewable_files.append({

                "path": path,

                "reason": "File could not be divided into reviewable chunks"

            })

            continue



        for chunk in chunks:

            section = (

                f"# FILE: {chunk['path']}\n"

                f"{chunk['content']}\n"

            )



            same_file_in_batch = any(

                item["path"] == chunk["path"]

                for item in current_batch

            )



            if (

                current_batch

                and (

                    current_size + len(section) > MAX_REVIEW_BATCH_SIZE

                    or same_file_in_batch

                )

            ):

                batches.append(current_batch)



                current_batch = []

                current_size = 0



            current_batch.append({

                "path": chunk["path"],

                "start_line": chunk["start_line"],

                "code": section

            })



            current_size += len(section)



    if current_batch:

        batches.append(current_batch)



    return batches, unreviewable_files





# --------------------------------------------------

# Pull repository

# --------------------------------------------------



# --------------------------------------------------

# Full-file language-specific static analysis

# --------------------------------------------------



def analyze_repository_static_files(files):

    """

    Run static analysis once on each complete original file.



    Python:

        Uses the existing Python AST analyzer.



    JavaScript:

        Uses the ESLint integration.



    Other languages:

        AI review remains enabled, but static analysis

        is not yet configured.

    """



    static_findings = []

    static_errors = []

    analyzed_languages = set()



    for file in files:

        path = file["path"]

        content = file["content"]



        language = detect_language(path)



        try:

            if language == "python":



                findings = analyze_python(content)



                analyzed_languages.add("python")



            elif language == "javascript":



                findings = analyze_javascript(

                    content,

                    file_path=path

                )



                analyzed_languages.add("javascript")



            else:

                continue



            if not isinstance(findings, list):

                continue



            for original_finding in findings:

                if not isinstance(original_finding, dict):

                    continue



                finding = dict(original_finding)



                # These line numbers are already relative

                # to the complete original file.

                finding["file_path"] = path



                finding.setdefault("evidence", "")

                finding.setdefault("confidence", 1.0)



                static_findings.append(finding)



        except Exception as error:



            logging.exception(

                "Static analysis failed for %s",

                path

            )



            static_errors.append({

                "file": path,

                "language": language,

                "error": str(error)

            })



    return {

        "findings": static_findings,

        "errors": static_errors,

        "languages": sorted(analyzed_languages)

    }



@router.get("/repositories/{owner}/{repo}/pull")

def pull_repository(

    owner: str,

    repo: str,

    branch: str = Query(..., min_length=1, max_length=255),

    current_user: User = Depends(get_current_user),

    db: Session = Depends(get_db)

):

    connection = get_github_connection(current_user, db)



    result = pull_repository_files(

        owner,

        repo,

        branch,

        connection,

        db

    )



    return {

        "success": True,

        "repository": f"{owner}/{repo}",

        "branch": result["branch"],

        "file_count": len(result["files"]),

        "skipped_files": result["skipped_files"],

        "skipped_file_details": result["skipped_file_details"],

        "tree_truncated": result["tree_truncated"],

        "files": result["files"],

        "combined_code": result["combined_code"]

    }





# --------------------------------------------------
# Review only the editor's selected file
# --------------------------------------------------

@router.post("/repositories/{owner}/{repo}/review-file")
def review_single_repository_file(
    owner: str,
    repo: str,
    request: SingleFileReviewRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Review only the supplied editor file.
    This endpoint deliberately does not pull or inspect other repository files.
    """
    connection = get_github_connection(current_user, db)

    path = validate_git_path(request.path)
    extension = os.path.splitext(path)[1].lower()
    if extension not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type for review: {extension or 'no extension'}"
        )

    if len(request.content) > MAX_REVIEW_SIZE:
        raise HTTPException(
            status_code=413,
            detail="Selected file exceeds the 30,000-character review limit."
        )

    file_item = {
        "path": path,
        "content": request.content
    }

    batches, unreviewable_files = build_review_batches([file_item])
    if not batches:
        reason = (
            unreviewable_files[0]["reason"]
            if unreviewable_files
            else "The selected file could not be prepared for review."
        )
        raise HTTPException(status_code=400, detail=reason)

    static_result = analyze_repository_static_files([file_item])
    all_findings = list(static_result["findings"])
    static_errors = static_result["errors"]

    expected_chunks = sum(len(batch) for batch in batches)
    successful_chunks = 0
    successful_batches = 0
    failed_batches = []
    ai_errors = []
    batch_summaries = []

    for batch_number, batch in enumerate(batches, start=1):
        batch_code = "".join(item["code"] for item in batch)
        batch_summary = ""
        batch_success = False

        try:
            batch_result = review_code(
                batch_code,
                run_static_analysis=False
            )
            engine = batch_result.get("analysis_engine") or {}
            if engine.get("ai_available", False):
                for original_finding in batch_result.get("findings", []):
                    if not isinstance(original_finding, dict):
                        continue
                    finding = dict(original_finding)
                    line_number = finding.get("line_number")
                    matching_item = next(
                        (
                            item for item in batch
                            if item["path"] == finding.get("file_path")
                        ),
                        batch[0] if len(batch) == 1 else None
                    )
                    if matching_item is None:
                        continue
                    if isinstance(line_number, int) and not isinstance(line_number, bool):
                        finding["line_number"] = (
                            line_number + matching_item["start_line"] - 1
                        )
                    finding["file_path"] = path
                    all_findings.append(finding)

                successful_chunks += len(batch)
                successful_batches += 1
                batch_success = True
                batch_summary = batch_result.get("summary") or "AI review completed."
            else:
                error_message = engine.get("ai_error") or "AI review unavailable."
                failed_batches.append({
                    "batch": batch_number,
                    "files": [path],
                    "error": error_message
                })
                ai_errors.append({
                    "batch": batch_number,
                    "file": path,
                    "error": error_message
                })
                batch_summary = "AI review failed."
        except Exception as error:
            logging.exception("Single-file AI review failed for %s", path)
            failed_batches.append({
                "batch": batch_number,
                "files": [path],
                "error": str(error)
            })
            ai_errors.append({
                "batch": batch_number,
                "file": path,
                "error": str(error)
            })
            batch_summary = "AI review failed."

        batch_summaries.append({
            "batch": batch_number,
            "files": [path],
            "summary": batch_summary,
            "ai_available": batch_success,
            "retried_individually": False
        })

    review_complete = (
        successful_chunks == expected_chunks
        and not unreviewable_files
        and not failed_batches
        and not static_errors
    )

    combined_findings = merge_findings([], all_findings)
    severity_order = {
        "critical": 0,
        "high": 1,
        "medium": 2,
        "low": 3,
        "info": 4
    }
    combined_findings.sort(
        key=lambda item: (
            severity_order.get((item.get("severity") or "").lower(), 5),
            item.get("file_path") or "",
            item.get("line_number") or 999999
        )
    )

    quality_score = (
        calculate_quality_score(combined_findings)
        if review_complete else None
    )

    if review_complete:
        summary = f"Selected file {path} was reviewed successfully."
    else:
        summary = (
            f"Review of {path} is incomplete. "
            "AI review or one or more static-analysis checks did not finish successfully."
        )

    result = {
        "summary": summary,
        "quality_score": quality_score,
        "review_complete": review_complete,
        "findings_count": len(combined_findings),
        "findings": combined_findings,
        "analysis_engine": {
            "static_rules": "python_ast_and_eslint_per_full_file",
            "ai_model": "qwen2.5-coder:7b",
            "ai_available": successful_chunks > 0,
            "ai_error": ai_errors or None,
            "static_analyzer": "Python AST and ESLint on the complete selected file",
            "static_languages": static_result["languages"],
            "static_analysis_errors": static_errors or None,
            "deduplication": "enabled",
            "review_batches": len(batches),
            "successful_batches": successful_batches,
            "failed_batches": len(failed_batches),
            "review_complete": review_complete
        },
        "batch_summaries": batch_summaries
    }

    saved_review = Review(
        user_id=current_user.id,
        code=f"# FILE: {path}\n{request.content}",
        review_data=result
    )
    db.add(saved_review)
    db.commit()
    db.refresh(saved_review)

    reviewed = review_complete
    return {
        "success": True,
        "scope": "file",
        "repository": f"{owner}/{repo}",
        "branch": request.branch,
        "review_id": saved_review.id,
        "file_count": 1,
        "reviewed_files": 1 if reviewed else 0,
        "reviewed_file_paths": [path] if reviewed else [],
        "skipped_files": len(unreviewable_files),
        "skipped_file_details": unreviewable_files,
        "tree_truncated": False,
        "review_batches": len(batches),
        "successful_batches": successful_batches,
        "failed_batches": failed_batches,
        "review": result
    }




# --------------------------------------------------

# Review a pulled repository

# --------------------------------------------------





@router.post("/repositories/{owner}/{repo}/review")

def review_repository(

    owner: str,

    repo: str,

    request: RepositoryReviewRequest,

    current_user: User = Depends(get_current_user),

    db: Session = Depends(get_db)

):

    connection = get_github_connection(current_user, db)



    pulled = pull_repository_files(

        owner,

        repo,

        request.branch,

        connection,

        db

    )



    if not pulled["files"]:

        raise HTTPException(

            status_code=400,

            detail="No supported source files were found in this branch."

        )



    batches, unreviewable_files = build_review_batches(

        pulled["files"]

    )



    if not batches:

        raise HTTPException(

            status_code=400,

            detail="No files could fit into the review batches."

        )



    # --------------------------------------------------

    # STEP 1: Static analysis on complete original files

    # --------------------------------------------------



    static_result = analyze_repository_static_files(

        pulled["files"]

    )



    # These findings already have original file-relative

    # line numbers. Never apply batch offsets to them.

    all_findings = list(static_result["findings"])



    static_analysis_errors = static_result["errors"]



    batch_summaries = []

    failed_batches = []

    ai_errors = []



    successful_batches = 0



    # Count how many chunks each file requires.

    expected_chunks_by_file = {}



    for batch in batches:

        for item in batch:

            path = item["path"]



            expected_chunks_by_file[path] = (

                expected_chunks_by_file.get(path, 0) + 1

            )



    successful_chunks_by_file = {}



    # --------------------------------------------------

    # Helper: process individual retry results

    # --------------------------------------------------



    def process_review_result(item, review_result):

        """

        Collect AI findings from an individual chunk.



        Static analysis is disabled for these calls because

        it has already run on complete original files.

        """



        engine = review_result.get("analysis_engine") or {}



        findings = review_result.get("findings", [])



        if not isinstance(findings, list):

            findings = []



        line_offset = item["start_line"] - 1



        for original_finding in findings:



            if not isinstance(original_finding, dict):

                continue



            finding = dict(original_finding)



            line_number = finding.get("line_number")



            if (

                isinstance(line_number, int)

                and not isinstance(line_number, bool)

            ):

                finding["line_number"] = (

                    line_number + line_offset

                )



            finding["file_path"] = item["path"]



            all_findings.append(finding)



        if not engine.get("ai_available", False):

            return False, (

                engine.get("ai_error")

                or "AI review unavailable"

            )



        path = item["path"]



        successful_chunks_by_file[path] = (

            successful_chunks_by_file.get(path, 0) + 1

        )



        return True, None



    # --------------------------------------------------

    # STEP 2: AI review using smaller batches

    # --------------------------------------------------



    try:



        for batch_number, batch in enumerate(batches, start=1):



            batch_code = "".join(

                item["code"]

                for item in batch

            )



            batch_file_paths = [

                item["path"]

                for item in batch

            ]



            batch_success = False

            batch_retried = False

            batch_summary = ""



            try:



                # Static analysis is disabled here.

                # It has already run on the full original files.

                batch_result = review_code(

                    batch_code,

                    run_static_analysis=False

                )



                success = (

                    batch_result.get(

                        "analysis_engine", {}

                    ).get("ai_available", False)

                )



                if success:



                    for original_finding in batch_result.get(

                        "findings", []

                    ):



                        if not isinstance(original_finding, dict):

                            continue



                        finding = dict(original_finding)



                        file_path = finding.get("file_path")



                        matching_item = next(

                            (

                                item for item in batch

                                if item["path"] == file_path

                            ),

                            None

                        )



                        if matching_item is None:

                            continue



                        line_number = finding.get("line_number")



                        if (

                            isinstance(line_number, int)

                            and not isinstance(line_number, bool)

                        ):

                            finding["line_number"] = (

                                line_number

                                + matching_item["start_line"]

                                - 1

                            )



                        finding["file_path"] = matching_item["path"]



                        all_findings.append(finding)



                    for item in batch:



                        path = item["path"]



                        successful_chunks_by_file[path] = (

                            successful_chunks_by_file.get(path, 0) + 1

                        )



                    batch_success = True



                    batch_summary = batch_result.get(

                        "summary",

                        ""

                    )



                else:



                    engine = (

                        batch_result.get("analysis_engine") or {}

                    )



                    error_message = (

                        engine.get("ai_error")

                        or "AI review unavailable"

                    )



                    # Retry failed multi-file batches individually.

                    if len(batch) > 1:



                        batch_retried = True

                        retry_results = []



                        for item in batch:



                            try:



                                individual_result = review_code(

                                    item["code"],

                                    run_static_analysis=False

                                )



                                item_success, item_error = (

                                    process_review_result(

                                        item,

                                        individual_result

                                    )

                                )



                                retry_results.append({

                                    "item": item,

                                    "success": item_success,

                                    "error": item_error

                                })



                            except Exception as retry_error:



                                logging.exception(

                                    "Individual AI retry failed: %s",

                                    item["path"]

                                )



                                retry_results.append({

                                    "item": item,

                                    "success": False,

                                    "error": str(retry_error)

                                })



                        batch_success = all(

                            result["success"]

                            for result in retry_results

                        )



                        if batch_success:



                            batch_summary = (

                                "Original batch failed, but all files "

                                "were successfully reviewed individually."

                            )



                        else:



                            for retry_result in retry_results:



                                if retry_result["success"]:

                                    continue



                                item = retry_result["item"]

                                item_error = retry_result["error"]



                                failed_batches.append({

                                    "batch": batch_number,

                                    "files": [item["path"]],

                                    "error": item_error

                                })



                                ai_errors.append({

                                    "batch": batch_number,

                                    "file": item["path"],

                                    "error": item_error

                                })



                            batch_summary = (

                                "Some individual file retries failed."

                            )



                    else:



                        item = batch[0]



                        failed_batches.append({

                            "batch": batch_number,

                            "files": [item["path"]],

                            "error": error_message

                        })



                        ai_errors.append({

                            "batch": batch_number,

                            "file": item["path"],

                            "error": error_message

                        })



                        batch_summary = "AI review failed."



            except Exception as error:



                logging.exception(

                    "Repository review batch %s failed",

                    batch_number

                )



                if len(batch) > 1:



                    batch_retried = True

                    retry_results = []



                    for item in batch:



                        try:



                            individual_result = review_code(

                                item["code"],

                                run_static_analysis=False

                            )



                            item_success, item_error = (

                                process_review_result(

                                    item,

                                    individual_result

                                )

                            )



                            retry_results.append({

                                "item": item,

                                "success": item_success,

                                "error": item_error

                            })



                        except Exception as retry_error:



                            logging.exception(

                                "Individual retry failed for %s",

                                item["path"]

                            )



                            retry_results.append({

                                "item": item,

                                "success": False,

                                "error": str(retry_error)

                            })



                    batch_success = all(

                        result["success"]

                        for result in retry_results

                    )



                    for retry_result in retry_results:



                        if retry_result["success"]:

                            continue



                        item = retry_result["item"]

                        item_error = retry_result["error"]



                        failed_batches.append({

                            "batch": batch_number,

                            "files": [item["path"]],

                            "error": item_error

                        })



                        ai_errors.append({

                            "batch": batch_number,

                            "file": item["path"],

                            "error": item_error

                        })



                    batch_summary = (

                        "Batch failed initially; individual retries "

                        "were attempted."

                    )



                else:



                    item = batch[0]



                    failed_batches.append({

                        "batch": batch_number,

                        "files": [item["path"]],

                        "error": str(error)

                    })



                    ai_errors.append({

                        "batch": batch_number,

                        "file": item["path"],

                        "error": str(error)

                    })



                    batch_summary = "AI review failed."



            if batch_success:

                successful_batches += 1



            batch_summaries.append({

                "batch": batch_number,

                "files": batch_file_paths,

                "summary": batch_summary,

                "ai_available": batch_success,

                "retried_individually": batch_retried

            })



        # --------------------------------------------------

        # STEP 3: Calculate review coverage

        # --------------------------------------------------



        reviewed_files = {

            path

            for path, expected_count in expected_chunks_by_file.items()

            if (

                successful_chunks_by_file.get(path, 0)

                == expected_count

            )

        }



        # Merge static and AI findings.

        # Static findings were inserted first, preserving

        # their deterministic line numbers and evidence.

        combined_findings = merge_findings(

            [],

            all_findings

        )



        severity_order = {

            "critical": 0,

            "high": 1,

            "medium": 2,

            "low": 3,

            "info": 4,

        }



        combined_findings.sort(

            key=lambda item: (

                severity_order.get(

                    item.get("severity"),

                    5

                ),

                item.get("file_path") or "",

                item.get("line_number") or 999999,

            )

        )



        total_batches = len(batches)



        total_skipped_files = (

            pulled["skipped_files"]

            + len(unreviewable_files)

        )



        all_files_reviewed = (

            len(reviewed_files) == len(pulled["files"])

        )



        # A failed static-analysis tool also makes the review

        # incomplete, rather than implying all checks succeeded.

        review_complete = (

            all_files_reviewed

            and total_skipped_files == 0

            and not pulled["tree_truncated"]

            and successful_batches == total_batches

            and not failed_batches

            and not static_analysis_errors

        )



        # Never show a full quality score for an incomplete review.

        quality_score = (

            calculate_quality_score(combined_findings)

            if review_complete

            else None

        )



        if review_complete:



            summary_status = (

                "All repository files were reviewed successfully."

            )



        elif len(reviewed_files) > 0:



            summary_status = (

                "The repository review is incomplete. "

                "Some files, static-analysis checks, or chunks "

                "could not be reviewed."

            )



        else:



            summary_status = (

                "AI review was unavailable for the repository."

            )



        # --------------------------------------------------

        # STEP 4: Save review history

        # --------------------------------------------------



        result = {

            "summary": summary_status,

            "quality_score": quality_score,

            "review_complete": review_complete,

            "findings_count": len(combined_findings),

            "findings": combined_findings,



            "analysis_engine": {

                "static_rules": (

                    "python_ast_and_eslint_per_full_file"

                ),

                "ai_model": "qwen2.5-coder:7b",

                "ai_available": len(reviewed_files) > 0,

                "ai_error": ai_errors if ai_errors else None,



                "static_analyzer": (

                    "Python AST and ESLint on complete files"

                ),



                "static_languages": static_result["languages"],



                "static_analysis_errors": (

                    static_analysis_errors

                    if static_analysis_errors

                    else None

                ),



                "deduplication": "enabled",

                "review_batches": total_batches,

                "successful_batches": successful_batches,

                "failed_batches": len(failed_batches),

                "review_complete": review_complete

            },



            "batch_summaries": batch_summaries

        }



        saved_review = Review(

            user_id=current_user.id,

            code=pulled["combined_code"],

            review_data=result

        )



        db.add(saved_review)

        db.commit()

        db.refresh(saved_review)



        return {

            "success": True,

            "repository": f"{owner}/{repo}",

            "branch": request.branch,

            "review_id": saved_review.id,



            "file_count": len(pulled["files"]),

            "reviewed_files": len(reviewed_files),

            "reviewed_file_paths": sorted(reviewed_files),



            "skipped_files": total_skipped_files,



            "skipped_file_details": (

                pulled["skipped_file_details"]

                + unreviewable_files

            ),



            "tree_truncated": pulled["tree_truncated"],



            "review_batches": total_batches,

            "successful_batches": successful_batches,

            "failed_batches": failed_batches,



            "review": result

        }



    except HTTPException:

        db.rollback()

        raise



    except Exception:



        db.rollback()



        logging.exception(

            "GitHub repository review failed"

        )



        raise HTTPException(

            status_code=500,

            detail="Repository review failed. Check the backend terminal."

        )





# --------------------------------------------------

# Push changes to a NEW branch

# --------------------------------------------------



def validate_git_path(path):

    normalized = path.replace("\\", "/")



    if (

        normalized.startswith("/")

        or "\x00" in normalized

        or any(part in ("", ".", "..") for part in normalized.split("/"))

    ):

        raise HTTPException(

            status_code=400,

            detail=f"Invalid repository file path: {path}"

        )



    return normalized





def validate_branch_name(name):

    if (

        not name

        or name.startswith("/")

        or name.endswith("/")

        or ".." in name

        or name.endswith(".")

        or "//" in name

        or " " in name

        or any(char in name for char in ["~", "^", ":", "?", "*", "[", "\\"])

        or name.startswith("-")

    ):

        raise HTTPException(

            status_code=400,

            detail=f"Invalid Git branch name: {name}"

        )





@router.post("/repositories/{owner}/{repo}/push")
def push_repository_changes(
    owner: str,
    repo: str,
    request: PushChangesRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Push exactly one file to an existing branch or a newly created branch."""
    connection = get_github_connection(current_user, db)

    validate_branch_name(request.base_branch)
    if request.target == "new":
        if not request.new_branch:
            raise HTTPException(
                status_code=400,
                detail="new_branch is required when target is 'new'."
            )
        validate_branch_name(request.new_branch)
        if request.base_branch == request.new_branch:
            raise HTTPException(
                status_code=400,
                detail="The new branch must be different from the base branch."
            )
        target_branch = request.new_branch
    else:
        target_branch = request.base_branch

    path = validate_git_path(request.file.path)
    if len(request.file.content) > MAX_REVIEW_SIZE:
        raise HTTPException(
            status_code=413,
            detail="Pushed file exceeds the 30,000-character limit."
        )

    owner_path = quote(owner, safe="")
    repo_path = quote(repo, safe="")
    base_ref = quote(request.base_branch, safe="")

    # Resolve the base branch and its current commit/tree.
    base_data = github_api_request(
        "GET",
        f"/repos/{owner_path}/{repo_path}/git/ref/heads/{base_ref}",
        connection,
        db
    )
    base_commit_sha = base_data["object"]["sha"]
    base_commit = github_api_request(
        "GET",
        f"/repos/{owner_path}/{repo_path}/git/commits/{base_commit_sha}",
        connection,
        db
    )
    base_tree_sha = base_commit["tree"]["sha"]

    # Create one blob and one tree entry only. No other pulled files are sent.
    blob = github_api_request(
        "POST",
        f"/repos/{owner_path}/{repo_path}/git/blobs",
        connection,
        db,
        json_data={"content": request.file.content, "encoding": "utf-8"}
    )
    new_tree = github_api_request(
        "POST",
        f"/repos/{owner_path}/{repo_path}/git/trees",
        connection,
        db,
        json_data={
            "base_tree": base_tree_sha,
            "tree": [{
                "path": path,
                "mode": "100644",
                "type": "blob",
                "sha": blob["sha"]
            }]
        }
    )
    new_commit = github_api_request(
        "POST",
        f"/repos/{owner_path}/{repo_path}/git/commits",
        connection,
        db,
        json_data={
            "message": request.commit_message,
            "tree": new_tree["sha"],
            "parents": [base_commit_sha]
        }
    )

    if request.target == "new":
        try:
            ref_result = github_api_request(
                "POST",
                f"/repos/{owner_path}/{repo_path}/git/refs",
                connection,
                db,
                json_data={
                    "ref": f"refs/heads/{target_branch}",
                    "sha": new_commit["sha"]
                }
            )
        except HTTPException as exc:
            if exc.status_code == 422:
                raise HTTPException(
                    status_code=409,
                    detail="That branch already exists. Choose another branch name."
                )
            raise
        message = "The selected file was pushed to a new GitHub branch."
    else:
        # Update only the chosen branch reference; GitHub rejects protected refs
        # when the account is not allowed to push to them.
        ref_result = github_api_request(
            "PATCH",
            f"/repos/{owner_path}/{repo_path}/git/refs/heads/{base_ref}",
            connection,
            db,
            json_data={"sha": new_commit["sha"], "force": False}
        )
        message = "The selected file was pushed to the existing GitHub branch."

    return {
        "success": True,
        "message": message,
        "repository": f"{owner}/{repo}",
        "target": request.target,
        "base_branch": request.base_branch,
        "branch": target_branch,
        "new_branch": target_branch if request.target == "new" else None,
        "file_path": path,
        "files_pushed": 1,
        "commit_sha": new_commit["sha"],
        "branch_url": f"https://github.com/{owner}/{repo}/tree/{quote(target_branch, safe='/')}",
        "commit_url": new_commit.get("html_url")
    }
