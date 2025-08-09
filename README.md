## Indeed HR Job Scraper

Monitors Indeed for Human Resources roles around Richmond/Vancouver and emails you when new postings appear. Runs every 15 minutes, only sends email if new jobs are found, and stores results locally for de-duplication.

### Features

- **Automated monitoring**: Searches multiple HR job titles on a 15‑minute schedule
- **Email alerts**: HTML email only when new jobs are discovered
- **Anti-detection**: SeleniumBase with undetected-chromedriver and ad-blocking
- **Smart storage**: De-duplicates by job id; caps history size
- **Verbose logging**: Detailed scraping and email status in console and file

### Quick start

1) Install dependencies

```bash
pip install -r requirements.txt
```

2) Configure environment (recommended)

```bash
export SENDER_EMAIL="your-gmail@gmail.com"
export EMAIL_APP_PASSWORD="your-app-password"   # Gmail App Password
export RECIPIENT_EMAIL="recipient@gmail.com"

# Optional proxy (one of these if needed)
export SCRAPER_PROXY="http://user:pass@host:port"
export HTTP_PROXY="http://host:port"
export HTTPS_PROXY="http://host:port"
```

3) Test email delivery

```bash
python test_email.py
```

4) Run the scraper (continuous)

```bash
python jobs.py
```

The program runs an immediate scrape, then repeats every 15 minutes. An email is sent only when new, unseen jobs are found in a given cycle.

### Configuration

Edit `config.py` to adjust:

- **Job search**: `JOB_CONFIG['job_titles']`, `location`, `search_radius`, `job_type`, `base_url`
- **Scraper timing**: `SCRAPER_CONFIG['min_delay_between_searches']`, `max_delay_between_searches` (intra-cycle pacing)
- **Storage limits**: `SCRAPER_CONFIG['max_jobs_to_store']`, `max_seen_jobs`
- **Email**: See env vars above; defaults are provided but env is recommended

Note: The schedule is fixed at 15 minutes in `jobs.py`. Change `interval_min` there if you need a different cadence.

### What gets saved

- `scraped_jobs_data.json`: rolling list of recent job records
- `seen_jobs.json`: set of seen job ids for de-duplication
- `seleniumbase_scraper.log`: detailed runtime log

Each job contains: `id`, `title`, `company`, `location`, `url`, `source`, `date_posted`, `scraped_at`.

### Logging & observability

- Logs to console and `seleniumbase_scraper.log`
- Shows browser launch options, open/refresh attempts, CAPTCHA handling, elements visibility waits
- Logs each parsed job and duplicates skipped, persistence stats, sleep durations
- Email logs include SMTP connection, STARTTLS, login, recipient, and errors

### Gmail setup (for alerts)

1. Enable 2‑Step Verification on your Gmail
2. Create an App Password (Google Account → Security → App Passwords → Mail)
3. Use that value for `EMAIL_APP_PASSWORD`

### File structure

```
finalCrawl/
├── jobs.py                   # Main scraper (scheduled, emails on new jobs)
├── config.py                 # Search, scraper, storage, and email config
├── test_email.py             # SMTP connectivity test
├── requirements.txt          # Dependencies
├── README.md                 # This file
├── scraped_jobs_data.json    # Rolling job data (generated)
├── seen_jobs.json            # De-duplication ids (generated)
└── downloaded_files/ad_block # Ad-block extension used by SeleniumBase
```

### Troubleshooting

- No jobs found: verify Chrome is installed; adjust job titles/location in `config.py`
- CAPTCHA/Cloudflare: the scraper retries and clicks the Turnstile widget; consider increasing delays
- Email failures: re-run `python test_email.py`; ensure App Password is correct; check network/SMTP blocking
- Proxy: set `SCRAPER_PROXY`/`HTTP_PROXY`/`HTTPS_PROXY` env vars

### Legal & usage notes

- Respect the site’s Terms of Service and robots.txt
- Keep reasonable rates; defaults include randomized delays
- Intended for personal/educational use

—

For issues, check `seleniumbase_scraper.log` and the JSON files for context.
