import json
import os
import time
import random
import logging
import urllib.parse
import smtplib
import hashlib
import threading
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from datetime import datetime
from seleniumbase import SB
import schedule
from config import (
    get_job_config,
    get_file_paths,
    get_scraper_config,
    get_email_config,
)
scraper_lock = threading.Lock()
def configure_logging():
    logger = logging.getLogger()
    if logger.handlers:
        return
    logger.setLevel(logging.INFO)
    formatter = logging.Formatter("%(asctime)s - %(levelname)s - %(message)s")
    ch = logging.StreamHandler()
    ch.setFormatter(formatter)
    logger.addHandler(ch)
    fh = logging.FileHandler("seleniumbase_scraper.log")
    fh.setFormatter(formatter)
    logger.addHandler(fh)
def mask_proxy(proxy):
    if not proxy:
        return ""
    try:
        parsed = urllib.parse.urlparse(proxy)
        netloc = parsed.hostname or ""
        if parsed.port:
            netloc += f":{parsed.port}"
        return f"{parsed.scheme}://{netloc}"
    except Exception:
        return "(proxy set)"
def build_search_url(job_title, job_cfg):
    base_url = job_cfg.get("base_url", "https://ca.indeed.com").rstrip("/")
    location = job_cfg.get("location", "").strip()
    radius = job_cfg.get("search_radius", "25")
    job_type = job_cfg.get("job_type", "fulltime")
    params = {
        "q": job_title,
        "l": location,
        "fromage": "last",
        "sort": "date",
        "radius": radius,
        "jt": job_type,
    }
    return f"{base_url}/jobs?{urllib.parse.urlencode(params)}"
def load_json(path, default):
    if not os.path.exists(path):
        return default
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default
def save_json(path, data):
    tmp = f"{path}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)
def extract_job_id(url):
    try:
        parsed = urllib.parse.urlparse(url)
        qs = urllib.parse.parse_qs(parsed.query)
        if "jk" in qs and qs["jk"]:
            return qs["jk"][0]
        if "/viewjob?jk=" in url:
            return url.split("/viewjob?jk=")[1].split("&")[0]
        if "/clk?" in url:
            return qs.get("jk", [url.split("/")[-1]])[0]
    except Exception:
        pass
    job_id = url.split("/")[-1].split("?")[0] or f"url_{hash(url) % 1000000}"
    if job_id == "clk" or len(job_id) < 3:
        job_id = f"url_{hash(url) % 1000000}"
    return job_id
def normalize_url(href, base):
    if href.startswith("http"):
        return href
    return urllib.parse.urljoin(base, href)
def compute_job_signature(job):
    core_fields = [
        (job.get("title", "").strip().lower()),
        (job.get("company", "").strip().lower()),
        (job.get("location", "").strip().lower()),
        (job.get("date_posted", "").strip().lower()),
        (urllib.parse.urlsplit(job.get("url", ""))._replace(query="").geturl()),
    ]
    joined = "||".join(core_fields)
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()
def parse_jobs_from_page(sb):
    results = []
    container_selectors = [
        "div.job_seen_beacon",
        "div.jobsearch-SerpJobCard", 
        "div[data-jk]",
        "li.jobsearch-ResultsList__item",
        "div.slider_container",
    ]
    link_selectors = [
        "a[data-jk]",
        "a.jcs-JobTitle",
        "a.tapItem",
        "a[href*='/rc/clk'], a[href*='/pagead/'], a[href*='/company/']",
    ]
    containers = []
    for sel in container_selectors:
        try:
            items = sb.find_elements(sel)
            if items:
                containers.extend(items)
        except Exception:
            continue
    anchors = []
    for sel in link_selectors:
        try:
            found = sb.find_elements(sel)
            if found:
                anchors.extend(found)
        except Exception:
            continue
    base_url = sb.get_current_url().split('?')[0].split('#')[0]
    if not base_url.startswith('http'):
        base_url = "https://ca.indeed.com"
    logging.info(f"Parsing page: containers={len(containers)}, anchors={len(anchors)}")
    def extract_text_safe(el, sel_options):
        for s in sel_options:
            try:
                child = el.find_element("css selector", s)
                if child and child.text:
                    return child.text.strip()
            except Exception:
                continue
        return ""
    for el in containers:
        try:
            link_el = None
            for lsel in link_selectors:
                try:
                    link_el = el.find_element("css selector", lsel)
                    if link_el:
                        break
                except Exception:
                    continue
            if not link_el:
                continue
            href = link_el.get_attribute("href") or ""
            url = normalize_url(href, base_url)
            job_id = extract_job_id(url)
            title = (
                link_el.text.strip()
                if (link_el.text and link_el.text.strip())
                else extract_text_safe(el, [
                    "h2.jobTitle", "h2 span", "a.jcs-JobTitle span",
                ])
            )
            company = extract_text_safe(el, [
                "span.companyName", "div.company_location div.company",
                "span[data-testid='company-name']",
            ])
            location = extract_text_safe(el, [
                "div.companyLocation", "span.companyLocation",
                "div[data-testid='text-location']",
            ])
            date_posted = extract_text_safe(el, [
                "span.date", "span[data-testid='myJobsStateDate']",
            ])
            if not title:
                continue
            job_record = {
                "id": job_id,
                "title": title,
                "company": company,
                "location": location,
                "url": url,
                "source": "indeed",
                "date_posted": date_posted,
                "scraped_at": datetime.utcnow().isoformat() + "Z",
            }
            logging.info(
                "Job parsed: id=%s | title='%s' | company='%s' | location='%s'",
                job_id,
                (title[:100] + ("…" if len(title) > 100 else "")) if title else "",
                company,
                location,
            )
            results.append(job_record)
        except Exception:
            continue
    if not results and anchors:
        for a in anchors:
            try:
                href = a.get_attribute("href") or ""
                url = normalize_url(href, base_url)
                job_id = extract_job_id(url)
                title = a.text.strip() if a.text else ""
                if not title:
                    continue
                job_record = {
                    "id": job_id,
                    "title": title,
                    "company": "",
                    "location": "",
                    "url": url,
                    "source": "indeed",
                    "date_posted": "",
                    "scraped_at": datetime.utcnow().isoformat() + "Z",
                }
                logging.info(
                    "Anchor fallback job: id=%s | title='%s'",
                    job_id,
                    (title[:100] + ("…" if len(title) > 100 else "")) if title else "",
                )
                results.append(job_record)
            except Exception:
                continue
    logging.info(f"Parsed {len(results)} jobs from current page")
    return results
def scrape_with_seleniumbase(max_titles=None):
    job_cfg = get_job_config()
    file_paths = get_file_paths()
    scraper_cfg = get_scraper_config()
    seen_path = file_paths.get("seen_jobs", "seen_jobs.json")
    data_path = file_paths.get("scraped_jobs_data", "scraped_jobs_data.json")
    logging.info("Using data_path=%s, seen_path=%s", os.path.abspath(data_path), os.path.abspath(seen_path))
    seen_ids = set(load_json(seen_path, []))
    existing_data = load_json(data_path, [])
    id_to_signature = {}
    for rec in existing_data:
        rec_id = rec.get("id")
        if not rec_id:
            continue
        try:
            id_to_signature[rec_id] = compute_job_signature(rec)
        except Exception:
            continue
    titles = job_cfg.get("job_titles", [])
    if max_titles:
        titles = titles[:max_titles]
    all_new = []
    proxy_url = os.getenv("SCRAPER_PROXY") or os.getenv("HTTP_PROXY") or os.getenv("HTTPS_PROXY")
    logging.info(
        "Scraper config: location='%s', titles=%d, proxy=%s",
        job_cfg.get("location", ""),
        len(titles),
        mask_proxy(proxy_url) or "(none)",
    )
    logging.info(
        "Launching browser: uc=True, incognito=True, ad_block=True, headless=True, locale=en-CA, pls=none, proxy=%s",
        mask_proxy(proxy_url) or "(none)",
    )
    with SB(
            uc=True,
            test=False,
            incognito=True,
            ad_block=True,
            locale="en-CA",
            pls="none",
            headless=True,
            proxy=proxy_url if proxy_url else None,
    ) as sb:
        for idx, title in enumerate(titles, start=1):
            url = build_search_url(title, job_cfg)
            logging.info(f"Searching {idx}/{len(titles)}: '{title}' -> {url}")
            try:
                reconnect_1 = random.uniform(4.2, 7.2)
                logging.info(f"UC open with reconnect: {reconnect_1:.2f}s (attempt 1)")
                sb.uc_open_with_reconnect(url, reconnect_time=reconnect_1)
                current_url = sb.get_current_url()
                logging.info("Page opened. Current URL: %s", current_url)
                logging.info("Skipping CDP mode - using regular Selenium")
            except Exception as e1:
                try:
                    reconnect_2 = random.uniform(7.0, 10.5)
                    logging.info(f"UC open with reconnect: {reconnect_2:.2f}s (attempt 2)")
                    sb.uc_open_with_reconnect(url, reconnect_time=reconnect_2)
                    current_url = sb.get_current_url()
                    logging.info("Page opened (retry). Current URL: %s", current_url)
                    logging.info("Skipping CDP mode (retry) - using regular Selenium")
                except Exception as e2:
                    logging.warning("Failed to activate CDP Mode reliably; continuing. err1=%s err2=%s", e1, e2)
                    continue
            try:
                logging.info("Attempting CAPTCHA handler (uc_gui_click_captcha with retry)")
                sb.uc_gui_click_captcha(retry=True)
                time.sleep(2)
                logging.info("CAPTCHA handler invoked")
            except Exception as e:
                logging.info("CAPTCHA handler failed: %s. Continuing...", e)
            try:
                sb.wait_for_element_visible("div.job_seen_beacon, a.jcs-JobTitle, a.tapItem", timeout=18)
                logging.info("Content visible: job elements detected")
            except Exception as e_wait:
                try:
                    logging.info("No content yet (%s); refreshing page", e_wait)
                    sb.refresh_page()
                    time.sleep(3)
                    sb.wait_for_element_visible("div.job_seen_beacon, a.jcs-JobTitle, a.tapItem", timeout=12)
                    logging.info("Content visible after refresh")
                except Exception as e_refresh:
                    logging.warning(f"No results visible for '{title}'. Skipping. Reason: %s", e_refresh)
                    time.sleep(random.uniform(3, 5))
                    continue
            page_jobs = parse_jobs_from_page(sb)
            logging.info(f"Extracted {len(page_jobs)} jobs before dedup for '{title}'")
            new_jobs = []
            for j in page_jobs:
                job_id = j.get("id")
                if not job_id:
                    continue
                current_sig = compute_job_signature(j)
                if job_id not in seen_ids:
                    seen_ids.add(job_id)
                    id_to_signature[job_id] = current_sig
                    new_jobs.append(j)
                    logging.info("NEW JOB FOUND: id=%s title='%s'", job_id, (j.get("title", "")[:100] + ("…" if len(j.get("title", "")) > 100 else "")))
                else:
                    prev_sig = id_to_signature.get(job_id)
                    if prev_sig and prev_sig != current_sig:
                        id_to_signature[job_id] = current_sig
                        new_jobs.append(j)
                        logging.info("JOB UPDATED: id=%s title='%s'", job_id, (j.get("title", "")[:100] + ("…" if len(j.get("title", "")) > 100 else "")))
                    else:
                        logging.info("DUPLICATE SKIPPED: id=%s title='%s'", job_id, (j.get("title", "")[:100] + ("…" if len(j.get("title", "")) > 100 else "")))
            existing_data.extend(new_jobs)
            all_new.extend(new_jobs)
            max_jobs = scraper_cfg.get("max_jobs_to_store", 500)
            existing_data = existing_data[-max_jobs:]
            save_json(data_path, existing_data)
            save_json(seen_path, list(seen_ids)[-scraper_cfg.get("max_seen_jobs", 1000):])
            logging.info(
                "📊 Search Results for '%s': %d total jobs found, %d NEW jobs, %d duplicates skipped",
                title,
                len(page_jobs),
                len(new_jobs),
                len(page_jobs) - len(new_jobs)
            )
            sleep_secs = random.uniform(3, 5)
            logging.info("Sleeping %.2fs before next search", sleep_secs)
            time.sleep(sleep_secs)
    logging.info("🎯 CYCLE SUMMARY: Scraped %d job titles, found %d NEW jobs total", len(titles), len(all_new))
    return all_new
def send_email_with_retry(new_jobs, max_retries=3):
    if not new_jobs:
        logging.info("No new jobs to send email for")
        return True
    email_cfg = get_email_config()
    for attempt in range(1, max_retries + 1):
        try:
            logging.info("Preparing email for %d new jobs (attempt %d/%d)", len(new_jobs), attempt, max_retries)
            msg = MIMEMultipart()
            msg['From'] = email_cfg['sender_email']
            msg['To'] = email_cfg['recipient_email']
            msg['Subject'] = f"{len(new_jobs)} New HR Job(s) Found"
            parts = []
            for i, job in enumerate(new_jobs, 1):
                parts.append(
                    f"<div style='border:1px solid #ddd;padding:10px;margin:8px 0;'>"
                    f"<h3 style='margin:0 0 6px 0'>{i}. {job.get('title','')}</h3>"
                    f"<div><b>Company:</b> {job.get('company','')}</div>"
                    f"<div><b>Location:</b> {job.get('location','')}</div>"
                    f"<div><a href='{job.get('url','')}' target='_blank'>Open Listing</a></div>"
                    f"</div>"
                )
            html = (
                "<html><body>"
                f"<h2>New HR Jobs ({len(new_jobs)})</h2>"
                + "\n".join(parts)
                + "<p style='color:#666'>Automated alert from SeleniumBase scraper.</p>"
                + "</body></html>"
            )
            msg.attach(MIMEText(html, 'html'))
            smtp_host = email_cfg.get('smtp_server', 'smtp.gmail.com')
            smtp_port = int(email_cfg.get('smtp_port', 587))
            logging.info("Connecting to SMTP server %s:%s (attempt %d/%d)", smtp_host, smtp_port, attempt, max_retries)
            with smtplib.SMTP(smtp_host, smtp_port, timeout=30) as server:
                server.ehlo()
                server.starttls()
                logging.info("SMTP STARTTLS established")
                server.login(email_cfg['sender_email'], email_cfg['app_password'])
                logging.info("SMTP login successful for sender %s", email_cfg['sender_email'])
                server.send_message(msg)
            logging.info("Email alert sent successfully to %s", email_cfg['recipient_email'])
            return True
        except smtplib.SMTPAuthenticationError as e:
            logging.error("SMTP authentication failed (attempt %d/%d): %s", attempt, max_retries, e)
            if attempt == max_retries:
                return False
        except smtplib.SMTPRecipientsRefused as e:
            logging.error("SMTP recipient refused (attempt %d/%d): %s", attempt, max_retries, e)
            if attempt == max_retries:
                return False
        except smtplib.SMTPServerDisconnected as e:
            logging.error("SMTP server disconnected (attempt %d/%d): %s", attempt, max_retries, e)
            if attempt == max_retries:
                return False
        except smtplib.SMTPException as e:
            logging.error("SMTP error (attempt %d/%d): %s", attempt, max_retries, e)
            if attempt == max_retries:
                return False
        except Exception as e:
            logging.error("Unexpected error sending email (attempt %d/%d): %s", attempt, max_retries, e)
            if attempt == max_retries:
                return False
        if attempt < max_retries:
            retry_delay = 2 ** attempt
            logging.info("Waiting %ds before retry", retry_delay)
            time.sleep(retry_delay)
    return False
def main():
    configure_logging()
    logging.info("Starting SeleniumBase Indeed scraper (UC/CDP modes + scheduler)")
    interval_min = 15
    def run_cycle():
        if not scraper_lock.acquire(blocking=False):
            logging.warning("Another scraper run is already in progress, skipping this cycle")
            return
        try:
            logging.info("=== 15-MINUTE SCRAPING CYCLE STARTED ===")
            job_cfg = get_job_config()
            titles = job_cfg.get("job_titles", [])
            scraped_links_desc = f"HR jobs in {job_cfg.get('location', 'Richmond, BC')} for titles: {', '.join(titles[:3])}{'...' if len(titles) > 3 else ''}"
            logging.info("🔍 Scraped %s", scraped_links_desc)
            new_jobs = scrape_with_seleniumbase()
            if new_jobs:
                logging.info("✅ NEW JOBS FOUND: %d new HR positions discovered!", len(new_jobs))
                logging.info("📧 Sending email alert for %d new jobs", len(new_jobs))
                if send_email_with_retry(new_jobs):
                    logging.info("✅ Email alert sent successfully to recipient")
                else:
                    logging.error("❌ Failed to send email alert after all retries")
            else:
                logging.info("❌ NO NEW JOBS FOUND: All discovered jobs were already seen")
                logging.info("📧 Skipping email alert (no new jobs to report)")
            logging.info("=== 15-MINUTE SCRAPING CYCLE FINISHED ===")
        except Exception as e:
            logging.error("❌ Error during scraping cycle: %s", e)
        finally:
            scraper_lock.release()
    run_cycle()
    logging.info(f"Scheduling every {interval_min} minutes")
    schedule.every(interval_min).minutes.do(run_cycle)
    while True:
        schedule.run_pending()
        time.sleep(5)
if __name__ == "__main__":
    main()