#!/usr/bin/env python3
"""
HADDOCK24 Server submission script

This is a wrapper to automate submissions to the HADDOCK24 service portal.

Credentials are read from environment variables:
  WENMR_USER - Your email address
  WENMR_PASSWORD - Your password

Usage:
  export WENMR_USER="your-email@example.com"
  export WENMR_PASSWORD="your-password"
  python3 haddock24_wrapper.py job.json "run-name"
"""

import os
import re
import sys
import requests
from pathlib import Path

# =============================================================================
# CONFIGURATION
# =============================================================================
BASE_URL = "https://wenmr.science.uu.nl"

# =============================================================================
# CREDENTIALS - DO NOT HARDCODE THEM HERE!! READ THEM VIA SYSTEM VARIABLES
# =============================================================================
WENMR_USER = os.environ.get("WENMR_USER")
WENMR_PASSWORD = os.environ.get("WENMR_PASSWORD")

# =============================================================================
# HELPER FUNCTIONS
# =============================================================================


def login(session, base_url=BASE_URL, email=None, password=None):
    """Login via backend API, get JWT cookie."""
    # Use environment variables if not provided
    if email is None:
        email = WENMR_USER
    if password is None:
        password = WENMR_PASSWORD

    if not email or not password:
        print(
            "ERROR: Credentials not provided and environment variables WENMR_USER/WENMR_PASSWORD not set"
        )
        return False

    login_url = f"{base_url}/api/auth/login"

    print(f"Logging in to {login_url}...")
    response = session.post(login_url, json={"email": email, "password_hash": password})

    if response.status_code != 200:
        print(f"ERROR: Login failed with status {response.status_code}")
        try:
            error_data = response.json()
            print(f"Error response: {error_data}")
        except:
            print(f"Response: {response.text[:200]}")
        return False

    print("Login successful!")
    print(f"  Cookies set: {[c.name for c in session.cookies]}")

    # Validate token by getting user info
    validate_url = f"{base_url}/api/auth/validate"
    response = session.get(validate_url)

    if response.status_code != 200:
        print(f"ERROR: Token validation failed with status {response.status_code}")
        return False

    user_data = response.json()
    print(
        f"User info: {user_data.get('email')} (ID: {user_data.get('id')}, HADDOCK ID: {user_data.get('haddock_id')})"
    )
    print(f"User active: {user_data.get('active')}")

    if not user_data.get("active"):
        print("ERROR: User account is not activated!")
        return False

    return user_data


def extract_csrf_token(html):
    """Extract CSRF token from HTML form."""
    # Look for pattern like: <input id="csrf_token" name="csrf_token" type="hidden" value="...">
    match = re.search(r'<input[^>]*name="csrf_token"[^>]*value="([^"]*)"', html)
    if match:
        return match.group(1)
    return None


def extract_job_url(html, base_url):
    """Try to extract job URL from results page HTML."""
    # Look for canonical URL or links to the job
    # Pattern: /haddock2.4/run/{haddock_id}/{jobid}-{jobname}
    match = re.search(r'/haddock2\.4/run/(\d+)/(\d+-[^/\s"\']+)', html)
    if match:
        return f"{base_url}{match.group(0)}"
    return None


def submit_job(session, base_url=BASE_URL, params_file=None, runname=None):
    """Submit HADDOCK24 job via file upload."""
    submit_url = f"{base_url}/haddock2.4/submit_file/full"

    # Check file exists
    if not params_file:
        print("ERROR: No parameter file specified")
        return False, None

    if not Path(params_file).exists():
        print(f"ERROR: Parameter file not found: {params_file}")
        return False, None

    print(f"Submitting job to {submit_url}...")
    print(f"  Parameters file: {params_file}")
    print(f"  Job name: {runname}")
    print(f"  Cookies: {[c.name for c in session.cookies]}")

    # First, GET the form page to:
    # 1. Trigger Flask's auto_handle_auth_from_cookie() to log us in
    # 2. Get the CSRF token
    # 3. Get the session cookie from Flask
    print("  Step 1: Fetching form page to authenticate and get CSRF token...")
    form_response = session.get(submit_url)

    print(f"  Form page status: {form_response.status_code}")
    print(f"  Cookies after GET: {[c.name for c in session.cookies]}")

    if form_response.status_code != 200:
        print(f"  ERROR: Failed to get form page (status {form_response.status_code})")
        print(f"  Response: {form_response.text[:200]}")
        return False, None

    # Extract CSRF token from the form HTML
    csrf_token = extract_csrf_token(form_response.text)
    if csrf_token:
        print("  CSRF token found")
    else:
        print("  WARNING: No CSRF token found in form - submission might fail")

    # Prepare form data - read file content
    with open(params_file, "rb") as f:
        file_content = f.read()
    files = {"file": (Path(params_file).name, file_content, "application/json")}

    data = {
        "runname": runname,
        "protocol": "",  # Empty for custom parameters
        "redirect": "false",
        "covid": "false",
        "submit": "Submit",  # Must be 'Submit' to trigger submission
    }

    # Add CSRF token if we found one
    if csrf_token:
        data["csrf_token"] = csrf_token
        print("  Including CSRF token in submission...")

    # Set headers to match browser request
    headers = {
        "Origin": base_url,
        "Referer": f"{base_url}/haddock2.4/submit_file",
        "DNT": "1",
        "Upgrade-Insecure-Requests": "1",
    }

    print("  Step 2: Submitting form...")

    # Enable redirect following
    response = session.post(
        submit_url, files=files, data=data, headers=headers, allow_redirects=True
    )

    print(f"Response status: {response.status_code}")

    # Check if we were redirected
    if response.status_code == 302:
        location = response.headers.get("Location", "")
        if location:
            job_url = (
                f"{base_url}{location}" if not location.startswith("http") else location
            )
            print(f"SUCCESS: Job submitted! Redirect location: {job_url}")
            return True, job_url
        else:
            print("  WARNING: 302 redirect but no Location header")
            return True, None
    elif response.status_code == 200:
        # Check if we got the form page again (authentication issue)
        if "haddock_submit_file" in response.text:
            print("  ERROR: Got form page back - authentication failed")
            print(
                "  Check: 1) JWT cookie is set, 2) Flask can validate it, 3) User is activated"
            )
            return False, None
        else:
            # We got the results page directly (Flask rendered it instead of redirecting)
            # Try to extract the job URL from the HTML
            job_url = extract_job_url(response.text, base_url)
            if job_url:
                print("SUCCESS: Job submitted!")
                return True, job_url
            else:
                print("  Note: Could not extract job URL from response")
                return True, None
    else:
        print(f"ERROR: Submission failed with status {response.status_code}")
        try:
            error_data = response.json()
            print(f"Error response: {error_data}")
        except:
            print(f"Response: {response.text[:500]}")
        return False, None


def main():
    """Main function - login and submit a job."""
    print("=" * 70)
    print("HADDOCK24 Server submission script")
    print("=" * 70)
    print()

    # Parse command line arguments
    if len(sys.argv) < 2:
        print("Usage: python3 haddock24_wrapper.py <params.json> [runname]")
        sys.exit(1)

    params_file = sys.argv[1]
    runname = sys.argv[2] if len(sys.argv) > 2 else Path(params_file).stem

    # Check credentials are set
    if not WENMR_USER or not WENMR_PASSWORD:
        print("ERROR: Environment variables WENMR_USER and WENMR_PASSWORD must be set")
        print()
        print("Example:")
        print('  export WENMR_USER="your-email@example.com"')
        print('  export WENMR_PASSWORD="your-password"')
        print("  python3 haddock24_wrapper.py job.json runname")
        print()
        sys.exit(1)

    # Create session to persist cookies
    session = requests.Session()

    # Step 1: Login
    user_data = login(session, email=WENMR_USER, password=WENMR_PASSWORD)
    if not user_data:
        print("\nFATAL: Login failed. Cannot proceed.")
        sys.exit(1)

    print()

    # Step 2: Submit job
    success, job_url = submit_job(session, params_file=params_file, runname=runname)
    if not success:
        print("\nFATAL: Job submission failed.")
        sys.exit(1)

    print()

    # Final output
    print("=" * 70)
    if job_url:
        print(f"  Job URL: {job_url}")
    else:
        haddock_id = user_data.get("haddock_id", "")
        print(f"  Job submitted (URL not available)")
        if haddock_id:
            print(f"  Check jobs: {BASE_URL}/haddock2.4/run/{haddock_id}")
    print("=" * 70)


if __name__ == "__main__":
    main()
