import socket
import ipaddress
import urllib.parse
import requests
from bs4 import BeautifulSoup

import logging

logger = logging.getLogger(__name__)

def is_safe_ip(ip_str):
    try:
        ip = ipaddress.ip_address(ip_str)
        return not (ip.is_loopback or ip.is_private or ip.is_link_local or ip.is_multicast or ip.is_unspecified)
    except ValueError:
        return False

def check_ssrf_safety(url):
    try:
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme not in ('http', 'https'):
            return False, "Unsupported protocol. Only HTTP and HTTPS are allowed."
        
        hostname = parsed.hostname
        if not hostname:
            return False, "Invalid URL hostname."
        
        # Resolve hostname to IPs
        try:
            addr_info = socket.getaddrinfo(hostname, None)
        except socket.gaierror:
            return False, "Host address could not be resolved."
            
        for addr in addr_info:
            ip = addr[4][0]
            if not is_safe_ip(ip):
                return False, "Accessing private or local networks is forbidden."
        return True, None
    except Exception as e:
        return False, f"URL validation error: {str(e)}"

def safe_fetch_page(url, timeout=10, max_size=2*1024*1024):
    """
    Fetches page using redirection loop safety checks to prevent SSRF.
    """
    current_url = url
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36 WebMindAI-Bot/1.0'
    }
    
    logger.info(f"safe_fetch_page: Starting secure request trace for: {url}")
    # Cap redirects at 5
    for _ in range(5):
        is_safe, error_msg = check_ssrf_safety(current_url)
        if not is_safe:
            logger.warning(f"safe_fetch_page: SSRF check blocked access to unsafe destination: {current_url}")
            raise ValueError(error_msg)
            
        logger.info(f"safe_fetch_page: SSRF validation passed for {current_url}. Emitting GET request...")
        # Perform request without following redirect automatically
        response = requests.get(current_url, headers=headers, timeout=timeout, allow_redirects=False, stream=True)
        
        # Check size constraints (max 2MB)
        content_length = response.headers.get('Content-Length')
        if content_length and int(content_length) > max_size:
            raise ValueError(f"Content length exceeds secure size limit ({max_size} bytes).")
            
        # Read stream up to max_size
        content = b""
        for chunk in response.iter_content(chunk_size=1024*64):
            content += chunk
            if len(content) > max_size:
                raise ValueError("Response body size exceeds secure limit.")
                
        # If redirected, follow
        if response.status_code in (301, 302, 303, 307, 308):
            next_url = response.headers.get('Location')
            if not next_url:
                break
            # Resolve relative redirect URLs
            current_url = urllib.parse.urljoin(current_url, next_url)
            logger.info(f"safe_fetch_page: Following safe redirect destination: {current_url}")
        else:
            # We reached a terminal response
            # Assign decoded content back
            logger.info(f"safe_fetch_page: Fetch complete. Terminal URL: {response.url} (Status: {response.status_code}, Content Size: {len(content)} bytes)")
            return content.decode('utf-8', errors='replace'), response.url
            
    raise ValueError("Too many redirects.")

def extract_text_and_links(html_content, base_url):
    logger.info(f"extract_text_and_links: Formatting scraped HTML elements for URL: {base_url}")
    soup = BeautifulSoup(html_content, 'html.parser')
    
    # Extract title
    title = ""
    if soup.title and soup.title.string:
        title = soup.title.string.strip()
    if not title:
        h1 = soup.find('h1')
        if h1:
            title = h1.get_text().strip()
    if not title:
        title = base_url
        
    # Remove junk elements
    for element in soup(["script", "style", "nav", "footer", "iframe", "aside"]):
        element.decompose()
        
    # Extract readable text
    text_blocks = []
    content_area = soup.find(['article', 'main']) or soup.body or soup
    for paragraph in content_area.find_all(['p', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'li', 'td', 'div']):
        t = paragraph.get_text(separator=' ', strip=True)
        # Filter out very short strings
        if t and len(t) > 12:
            text_blocks.append(t)
            
    cleaned_text = "\n\n".join(text_blocks)
    
    # Extract links on same domain
    links = []
    base_domain = urllib.parse.urlparse(base_url).netloc
    
    for a in soup.find_all('a', href=True):
        href = a['href']
        full_url = urllib.parse.urljoin(base_url, href)
        parsed_link = urllib.parse.urlparse(full_url)
        
        # Ensure it has HTTP/HTTPS and is same domain
        if parsed_link.scheme in ('http', 'https') and parsed_link.netloc == base_domain:
            # Remove fragment links and normalize path
            clean_link = urllib.parse.urlunparse((
                parsed_link.scheme,
                parsed_link.netloc,
                parsed_link.path,
                parsed_link.params,
                parsed_link.query,
                ''
            ))
            links.append(clean_link)
            
    # De-duplicate links
    links = list(set(links))
    # Make sure we don't return the base url in the list of sublinks
    if base_url in links:
        links.remove(base_url)
        
    logger.info(f"extract_text_and_links: Parsing complete. Extracted text size: {len(cleaned_text)} chars, same-domain sublinks found: {len(links)}")
    return cleaned_text, title, links

def crawl_website(start_url, max_pages=5):
    """
    Crawls start_url and up to max_pages of same-domain links.
    Returns: list of dicts: [{'url': ..., 'title': ..., 'text': ...}]
    """
    to_crawl = [start_url]
    crawled = {}
    
    while to_crawl and len(crawled) < max_pages:
        current_url = to_crawl.pop(0)
        if current_url in crawled:
            continue
            
        try:
            html_content, final_url = safe_fetch_page(current_url)
            
            # Recheck safety of final url (destination of redirection)
            if final_url != current_url:
                is_safe, error = check_ssrf_safety(final_url)
                if not is_safe:
                    continue
                    
            text, title, found_links = extract_text_and_links(html_content, final_url)
            
            # Avoid empty pages
            if not text.strip():
                continue
                
            crawled[current_url] = {
                'url': final_url,
                'title': title,
                'text': text
            }
            
            # Queue links we haven't crawled yet
            for link in found_links:
                if link not in crawled and link not in to_crawl:
                    to_crawl.append(link)
        except Exception as e:
            # If the base URL fails, we raise. If subpages fail, we log and continue.
            if current_url == start_url:
                raise e
                
    return list(crawled.values())
