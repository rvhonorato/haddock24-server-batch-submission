# HADDOCK24 Submission Wrapper

This repository contains a semi-official Python script to submit HADDOCK24 jobs 
via the `wenmr.science.uu.nl` portal.

## Requirements

- Python 3.6+
- `requests` library

```bash
pip install requests
```

## Usage

Set credentials as environment variables and run:

```bash
export WENMR_USER="your-email@example.com"
export WENMR_PASSWORD="your-password"
python3 haddock24_wrapper.py <params.json> [runname]
```

> DO NOT write your credentials in the script!!
