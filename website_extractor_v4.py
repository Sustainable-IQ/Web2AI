"""
Website Content Extractor v2
Extracts main content from selected pages of a website to markdown files.
Features hierarchical URL tree for selective extraction.

Dependencies:
    pip install trafilatura requests beautifulsoup4

Usage:
    Standalone: python website_extractor.py
    As module:  from website_extractor import extract_website, WebsiteExtractor
"""

import re
import time
import xml.etree.ElementTree as ET
from urllib.parse import urlparse, urljoin
from pathlib import Path
from collections import defaultdict

# Core dependencies
import requests
from bs4 import BeautifulSoup
import trafilatura

# GUI (optional - for standalone use)
try:
    import tkinter as tk
    from tkinter import ttk, filedialog, messagebox
    HAS_TKINTER = True
except ImportError:
    HAS_TKINTER = False


class WebsiteExtractor:
    """
    Extracts main content from websites to markdown files.
    Can be used programmatically or via GUI.
    """
    
    def __init__(self, callback=None, timeout=15, delay=0.2, max_retries=3):
        """
        Args:
            callback: Optional function(message, progress) for status updates
            timeout: Request timeout in seconds
            delay: Delay between requests in seconds (rate limiting)
            max_retries: Maximum retries for failed requests
        """
        self.callback = callback or (lambda msg, prog: None)
        self.timeout = timeout
        self.delay = delay
        self.max_retries = max_retries
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
            'Accept-Language': 'en-US,en;q=0.5',
        })
        self._last_request_time = 0
    
    def _fetch(self, url: str, silent: bool = False) -> str | None:
        """Fetch URL content with retry logic and rate limiting."""
        # Rate limiting
        elapsed = time.time() - self._last_request_time
        if elapsed < self.delay:
            time.sleep(self.delay - elapsed)
        
        last_error = None
        for attempt in range(self.max_retries):
            try:
                self._last_request_time = time.time()
                r = self.session.get(url, timeout=self.timeout)
                r.raise_for_status()
                return r.text
            except requests.exceptions.HTTPError as e:
                status_code = e.response.status_code if e.response is not None else 0
                last_error = f"HTTP {status_code}"
                
                if status_code in (503, 429, 500, 502, 504):
                    # Retry on server errors / rate limiting
                    if attempt < self.max_retries - 1:
                        wait_time = (attempt + 1) * 2  # Exponential backoff
                        if not silent:
                            self.callback(f"Server busy ({status_code}), retrying in {wait_time}s...", -1)
                        time.sleep(wait_time)
                        continue
                elif status_code == 404:
                    last_error = "HTTP 404 - Page not found"
                
                if not silent:
                    self.callback(f"{last_error}: {url}", -1)
                return None
            except requests.exceptions.Timeout:
                last_error = "Timeout"
                if not silent:
                    self.callback(f"Timeout: {url}", -1)
                return None
            except requests.exceptions.ConnectionError as e:
                last_error = "Connection error"
                if not silent:
                    self.callback(f"Connection error: {url}", -1)
                return None
            except Exception as e:
                last_error = str(e)
                if not silent:
                    self.callback(f"Fetch error {url}: {e}", -1)
                return None
        
        return None
    
    def _parse_sitemap(self, sitemap_url: str, visited_sitemaps: set = None) -> list[str]:
        """Parse sitemap XML and return list of URLs."""
        if visited_sitemaps is None:
            visited_sitemaps = set()
        
        if sitemap_url in visited_sitemaps:
            return []
        visited_sitemaps.add(sitemap_url)
        
        urls = []
        content = self._fetch(sitemap_url, silent=True)  # Silent - we expect some 404s
        if not content:
            return urls
        
        try:
            root = ET.fromstring(content)
            ns = {'sm': 'http://www.sitemaps.org/schemas/sitemap/0.9'}
            
            # Check if it's a sitemap index
            sitemaps = root.findall('.//sm:sitemap/sm:loc', ns)
            if sitemaps:
                for sitemap in sitemaps:
                    if sitemap.text:
                        urls.extend(self._parse_sitemap(sitemap.text, visited_sitemaps))
            else:
                for loc in root.findall('.//sm:loc', ns):
                    if loc.text:
                        urls.append(loc.text)
        except ET.ParseError:
            pass
        
        return urls
    
    def _extract_navigation_links(self, base_url: str) -> tuple[set[str], set[str]]:
        """
        Extract navigation/menu links from homepage.
        
        Returns:
            Tuple of (internal_links, subdomain_links)
        """
        nav_links = set()
        subdomain_links = set()  # Links to related subdomains
        
        content = self._fetch(base_url)
        if not content:
            return nav_links, subdomain_links
        
        soup = BeautifulSoup(content, 'html.parser')
        parsed_base = urlparse(base_url)
        base_domain = parsed_base.netloc
        
        # Extract root domain (e.g., "goldstandard.org" from "www.goldstandard.org")
        domain_parts = base_domain.split('.')
        if len(domain_parts) >= 2:
            root_domain = '.'.join(domain_parts[-2:])  # e.g., "goldstandard.org"
        else:
            root_domain = base_domain
        
        # Look for nav, header, footer, menu elements
        nav_containers = soup.find_all(['nav', 'header', 'footer'])
        
        # Also look for common menu classes/IDs
        menu_patterns = ['menu', 'nav', 'navigation', 'header', 'footer', 'sitemap']
        for pattern in menu_patterns:
            nav_containers.extend(soup.find_all(class_=lambda x: x and pattern in str(x).lower()))
            nav_containers.extend(soup.find_all(id=lambda x: x and pattern in str(x).lower()))
        
        for container in nav_containers:
            for a in container.find_all('a', href=True):
                href = a['href']
                if href.startswith('#') or href.startswith('javascript:'):
                    continue
                full_url = urljoin(base_url, href)
                parsed = urlparse(full_url)
                
                # Skip non-http links
                if parsed.scheme not in ('http', 'https'):
                    continue
                
                clean_url = f"{parsed.scheme}://{parsed.netloc}{parsed.path.rstrip('/')}"
                
                # Skip file extensions
                if any(clean_url.endswith(ext) for ext in ('.png', '.jpg', '.gif', '.css', '.js', '.pdf', '.zip', '.svg')):
                    continue
                
                if parsed.netloc == base_domain or parsed.netloc == '':
                    # Same domain
                    if parsed.netloc == '':
                        clean_url = f"{parsed_base.scheme}://{base_domain}{parsed.path.rstrip('/')}"
                    nav_links.add(clean_url)
                elif root_domain in parsed.netloc and parsed.netloc != base_domain:
                    # Related subdomain (e.g., globalgoals.goldstandard.org)
                    subdomain_base = f"{parsed.scheme}://{parsed.netloc}"
                    subdomain_links.add(subdomain_base)
        
        return nav_links, subdomain_links
    
    def _crawl_from_seeds(self, seed_urls: list[str], base_domain: str, max_pages: int, existing_urls: set) -> list[str]:
        """Crawl starting from seed URLs, respecting max_pages limit."""
        visited = set(existing_urls)
        to_visit = list(seed_urls)
        found_urls = []
        
        while to_visit and len(found_urls) + len(existing_urls) < max_pages:
            url = to_visit.pop(0)
            
            # Normalize URL
            parsed = urlparse(url)
            clean_url = f"{parsed.scheme}://{parsed.netloc}{parsed.path.rstrip('/')}"
            
            if clean_url in visited:
                continue
            
            visited.add(clean_url)
            content = self._fetch(url)
            if not content:
                continue
            
            found_urls.append(clean_url)
            total_found = len(found_urls) + len(existing_urls)
            self.callback(f"Crawling... found {total_found} pages total", -1)
            
            soup = BeautifulSoup(content, 'html.parser')
            for a in soup.find_all('a', href=True):
                href = a['href']
                if href.startswith('#') or href.startswith('javascript:'):
                    continue
                    
                full_url = urljoin(url, href)
                parsed = urlparse(full_url)
                
                if parsed.netloc == base_domain:
                    new_clean = f"{parsed.scheme}://{parsed.netloc}{parsed.path.rstrip('/')}"
                    if not any(new_clean.endswith(ext) for ext in ('.png', '.jpg', '.gif', '.css', '.js', '.pdf', '.zip', '.svg', '.ico')):
                        if new_clean not in visited and new_clean not in to_visit:
                            to_visit.append(new_clean)
        
        return found_urls
    
    def _check_robots_for_sitemaps(self, base_url: str) -> list[str]:
        """Check robots.txt for sitemap URLs."""
        sitemaps = []
        parsed = urlparse(base_url)
        robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
        
        content = self._fetch(robots_url, silent=True)  # Silent - robots.txt might not exist
        if content:
            for line in content.split('\n'):
                line = line.strip()
                if line.lower().startswith('sitemap:'):
                    sitemap_url = line.split(':', 1)[1].strip()
                    # Only include if it's for this domain
                    if parsed.netloc in sitemap_url:
                        sitemaps.append(sitemap_url)
        
        return sitemaps
    
    def discover_urls(self, base_url: str, max_pages: int = 2000) -> tuple[list[str], set[str]]:
        """
        Discover URLs using hybrid approach: sitemap + navigation + crawling.
        
        Returns:
            Tuple of (urls_list, discovered_subdomains_set)
        """
        self.callback(f"Discovering pages from {base_url}...", 0)
        
        parsed = urlparse(base_url)
        base = f"{parsed.scheme}://{parsed.netloc}"
        base_domain = parsed.netloc
        
        all_urls = set()
        discovered_subdomains = set()
        
        # 1. Check robots.txt for sitemaps
        self.callback("Checking robots.txt for sitemaps...", 2)
        robot_sitemaps = self._check_robots_for_sitemaps(base_url)
        
        # 2. Try common sitemap locations
        sitemap_locations = robot_sitemaps + [
            urljoin(base, '/sitemap.xml'),
            urljoin(base, '/sitemap_index.xml'),
            urljoin(base, '/sitemap-index.xml'),
            urljoin(base, '/sitemaps.xml'),
            urljoin(base, '/sitemap/sitemap.xml'),
            urljoin(base, '/wp-sitemap.xml'),  # WordPress
        ]
        
        # Remove duplicates while preserving order
        seen = set()
        sitemap_locations = [x for x in sitemap_locations if not (x in seen or seen.add(x))]
        
        for sitemap_url in sitemap_locations:
            self.callback(f"Checking {sitemap_url}...", 5)
            sitemap_urls = self._parse_sitemap(sitemap_url)
            if sitemap_urls:
                all_urls.update(sitemap_urls)
                self.callback(f"Found {len(sitemap_urls)} pages in sitemap", 10)
                break  # Use first working sitemap
        
        sitemap_count = len(all_urls)
        
        # 3. Extract navigation links from homepage
        self.callback("Extracting navigation links...", 15)
        nav_links, subdomains = self._extract_navigation_links(base_url)
        all_urls.update(nav_links)
        discovered_subdomains.update(subdomains)
        nav_count = len(nav_links)
        
        if discovered_subdomains:
            self.callback(f"Found {nav_count} nav links + {len(discovered_subdomains)} related subdomains", 20)
        else:
            self.callback(f"Found {nav_count} navigation links", 20)
        
        # 4. Crawl from navigation entry points to find more pages
        if len(all_urls) < max_pages:
            # Prioritize crawling from navigation links (main sections)
            seed_urls = list(nav_links - set([base_url]))
            if seed_urls:
                self.callback(f"Crawling from {len(seed_urls)} entry points...", 25)
                crawled = self._crawl_from_seeds(seed_urls, base_domain, max_pages, all_urls)
                all_urls.update(crawled)
        
        # 5. If still not enough, do broader crawl from homepage
        if len(all_urls) < max_pages // 2:
            self.callback("Doing broader site crawl...", 50)
            crawled = self._crawl_from_seeds([base_url], base_domain, max_pages, all_urls)
            all_urls.update(crawled)
        
        total = len(all_urls)
        subdomain_msg = f" | {len(discovered_subdomains)} related subdomains found" if discovered_subdomains else ""
        self.callback(f"Discovery complete: {total} pages{subdomain_msg}", 100)
        
        return list(all_urls)[:max_pages], discovered_subdomains
    
    def extract_page(self, url: str) -> dict | None:
        """Extract main content from a single page."""
        try:
            html = self._fetch(url)
            if not html:
                return None
            
            content = trafilatura.extract(
                html,
                output_format='markdown',
                include_links=True,
                include_images=True,
                include_tables=True,
            )
            
            soup = BeautifulSoup(html, 'html.parser')
            title_tag = soup.find('title')
            title = title_tag.get_text().strip() if title_tag else urlparse(url).path
            
            if content:
                return {
                    'title': title,
                    'content': content,
                    'url': url
                }
        except Exception as e:
            self.callback(f"Error extracting {url}: {e}", -1)
        
        return None
    
    def url_to_filename(self, url: str) -> str:
        """Convert URL to a safe filename."""
        parsed = urlparse(url)
        path = parsed.path.strip('/')
        
        if not path:
            path = 'index'
        
        filename = re.sub(r'[^\w\-/]', '_', path)
        filename = filename.replace('/', '_')
        filename = re.sub(r'_+', '_', filename)
        
        return f"{filename}.md"
    
    def extract_urls(self, urls: list[str], output_dir: str) -> dict:
        """
        Extract specific URLs to markdown files.
        
        Args:
            urls: List of URLs to extract
            output_dir: Directory to save markdown files
            
        Returns:
            Dict with 'success', 'failed', 'total', 'failures' (list of {url, reason})
        """
        Path(output_dir).mkdir(parents=True, exist_ok=True)
        
        total = len(urls)
        if not urls:
            self.callback("No pages to extract!", 100)
            return {'success': 0, 'failed': 0, 'total': 0, 'failures': []}
        
        success = 0
        failed = 0
        failures = []  # Track failure reasons
        
        for i, url in enumerate(urls):
            progress = int((i / total) * 100)
            self.callback(f"Extracting ({i+1}/{total}): {url}", progress)
            
            result, error = self.extract_page_with_error(url)
            
            if result:
                filename = self.url_to_filename(url)
                filepath = Path(output_dir) / filename
                
                with open(filepath, 'w', encoding='utf-8') as f:
                    f.write(f"---\n")
                    f.write(f"title: {result['title']}\n")
                    f.write(f"source: {result['url']}\n")
                    f.write(f"---\n\n")
                    f.write(result['content'])
                
                success += 1
            else:
                failed += 1
                failures.append({'url': url, 'reason': error or 'Unknown error'})
        
        self.callback(f"Complete! {success} extracted, {failed} failed", 100)
        return {'success': success, 'failed': failed, 'total': total, 'failures': failures}
    
    def extract_page_with_error(self, url: str) -> tuple[dict | None, str | None]:
        """
        Extract main content from a single page, returning error reason if failed.
        
        Returns:
            Tuple of (result_dict, error_string). One will be None.
        """
        try:
            html = self._fetch(url)
            if not html:
                return None, "Failed to fetch (404/503/timeout)"
            
            content = trafilatura.extract(
                html,
                output_format='markdown',
                include_links=True,
                include_images=True,
                include_tables=True,
            )
            
            if not content:
                return None, "No extractable content (empty page or JS-only)"
            
            soup = BeautifulSoup(html, 'html.parser')
            title_tag = soup.find('title')
            title = title_tag.get_text().strip() if title_tag else urlparse(url).path
            
            return {
                'title': title,
                'content': content,
                'url': url
            }, None
            
        except Exception as e:
            return None, str(e)
    
    # Legacy method for backwards compatibility
    def extract_website(self, base_url: str, output_dir: str, max_pages: int = 100) -> dict:
        urls, _ = self.discover_urls(base_url, max_pages)  # Ignore subdomains for simple API
        return self.extract_urls(urls, output_dir)


class URLTree:
    """Builds a hierarchical tree structure from URLs."""
    
    def __init__(self, urls: list[str]):
        self.urls = urls
        self.tree = {}
        self.url_map = {}  # path -> full URL
        self._build_tree()
    
    def _build_tree(self):
        """Build tree structure from URLs."""
        for url in self.urls:
            parsed = urlparse(url)
            # Split path into segments
            path = parsed.path.strip('/')
            segments = path.split('/') if path else []
            
            # Build nested dict structure
            current = self.tree
            current_path = ''
            
            for segment in segments:
                current_path += '/' + segment
                if segment not in current:
                    current[segment] = {'_children': {}, '_urls': []}
                current[segment]['_urls'].append(url)
                current = current[segment]['_children']
            
            # Store mapping from path to URL
            full_path = '/' + path if path else '/'
            self.url_map[full_path] = url
    
    def get_children(self, path: str = '') -> list[tuple[str, int, bool]]:
        """
        Get children of a path.
        
        Returns:
            List of (name, url_count, has_children) tuples
        """
        segments = path.strip('/').split('/') if path.strip('/') else []
        
        current = self.tree
        for segment in segments:
            if segment in current:
                current = current[segment]['_children']
            else:
                return []
        
        children = []
        for name, data in current.items():
            url_count = len(data['_urls'])
            has_children = len(data['_children']) > 0
            children.append((name, url_count, has_children))
        
        return sorted(children, key=lambda x: x[0])
    
    def get_urls_under_path(self, path: str) -> list[str]:
        """Get all URLs under a given path."""
        path = path.strip('/')
        prefix = '/' + path if path else ''
        
        matching = []
        for url in self.urls:
            parsed = urlparse(url)
            url_path = parsed.path.rstrip('/')
            if url_path == prefix or url_path.startswith(prefix + '/'):
                matching.append(url)
        
        return matching


# === Module-level convenience function ===
def extract_website(url: str, output_dir: str, max_pages: int = 100, callback=None) -> dict:
    """Convenience function for programmatic use."""
    extractor = WebsiteExtractor(callback=callback)
    return extractor.extract_website(url, output_dir, max_pages)


# === GUI ===
if HAS_TKINTER:
    import threading
    
    class ExtractorGUI:
        """Tkinter GUI with hierarchical URL tree selection."""
        
        # Checkbox characters
        CHECKED = '☑'
        UNCHECKED = '☐'
        PARTIAL = '▣'
        
        def __init__(self):
            self.root = tk.Tk()
            self.root.title("Website Content Extractor")
            self.root.geometry("700x600")
            self.root.minsize(600, 500)
            
            self.extractor = None
            self.url_tree = None
            self.all_urls = []
            self.selected_urls = set()
            self.discovered_subdomains = set()  # Related subdomains found during discovery
            self.node_states = {}  # node_id -> 'checked', 'unchecked', 'partial'
            self.node_paths = {}   # node_id -> path
            self.is_running = False
            
            self.setup_ui()
        
        def setup_ui(self):
            # Main container
            main = ttk.Frame(self.root, padding="10")
            main.pack(fill=tk.BOTH, expand=True)
            
            # === Top section: URL input ===
            url_frame = ttk.LabelFrame(main, text="Website", padding="5")
            url_frame.pack(fill=tk.X, pady=(0, 10))
            
            self.url_var = tk.StringVar()
            url_entry = ttk.Entry(url_frame, textvariable=self.url_var, width=50)
            url_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 10))
            
            self.discover_btn = ttk.Button(url_frame, text="Discover Pages", command=self.start_discovery)
            self.discover_btn.pack(side=tk.RIGHT)
            
            # === Middle section: Tree view ===
            tree_frame = ttk.LabelFrame(main, text="Site Structure (click to expand, click checkbox to select)", padding="5")
            tree_frame.pack(fill=tk.BOTH, expand=True, pady=(0, 10))
            
            # Treeview with scrollbar
            tree_scroll_y = ttk.Scrollbar(tree_frame)
            tree_scroll_y.pack(side=tk.RIGHT, fill=tk.Y)
            
            tree_scroll_x = ttk.Scrollbar(tree_frame, orient=tk.HORIZONTAL)
            tree_scroll_x.pack(side=tk.BOTTOM, fill=tk.X)
            
            self.tree = ttk.Treeview(
                tree_frame, 
                yscrollcommand=tree_scroll_y.set,
                xscrollcommand=tree_scroll_x.set,
                selectmode='none'
            )
            self.tree.pack(fill=tk.BOTH, expand=True)
            
            tree_scroll_y.config(command=self.tree.yview)
            tree_scroll_x.config(command=self.tree.xview)
            
            # Configure tree columns
            self.tree['columns'] = ('pages',)
            self.tree.column('#0', width=400, minwidth=200)
            self.tree.column('pages', width=80, minwidth=60, anchor='center')
            self.tree.heading('#0', text='Path')
            self.tree.heading('pages', text='Pages')
            
            # Bind click events
            self.tree.bind('<Button-1>', self.on_tree_click)
            self.tree.bind('<<TreeviewOpen>>', self.on_tree_expand)
            
            # === Bottom section: Output and controls ===
            bottom_frame = ttk.Frame(main)
            bottom_frame.pack(fill=tk.X)
            
            # Output folder
            folder_frame = ttk.LabelFrame(bottom_frame, text="Output Folder", padding="5")
            folder_frame.pack(fill=tk.X, pady=(0, 10))
            
            self.folder_var = tk.StringVar()
            ttk.Entry(folder_frame, textvariable=self.folder_var, width=50).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 10))
            ttk.Button(folder_frame, text="Browse", command=self.browse_folder).pack(side=tk.RIGHT)
            
            # Selection info and extract button
            action_frame = ttk.Frame(bottom_frame)
            action_frame.pack(fill=tk.X, pady=(0, 10))
            
            # Selection count
            self.selection_var = tk.StringVar(value="Selected: 0 pages")
            ttk.Label(action_frame, textvariable=self.selection_var, font=('TkDefaultFont', 10, 'bold')).pack(side=tk.LEFT)
            
            # Quick select buttons
            ttk.Button(action_frame, text="Select All", command=self.select_all).pack(side=tk.LEFT, padx=(20, 5))
            ttk.Button(action_frame, text="Select None", command=self.select_none).pack(side=tk.LEFT, padx=(0, 5))
            ttk.Button(action_frame, text="Add URLs...", command=self.add_manual_urls).pack(side=tk.LEFT, padx=(0, 20))
            
            # Extract button
            self.extract_btn = ttk.Button(action_frame, text="Extract Selected", command=self.start_extraction, state='disabled')
            self.extract_btn.pack(side=tk.RIGHT)
            
            # Progress bar
            self.progress = ttk.Progressbar(bottom_frame, mode='determinate')
            self.progress.pack(fill=tk.X, pady=(0, 5))
            
            # Status
            self.status_var = tk.StringVar(value="Enter a URL and click 'Discover Pages'")
            ttk.Label(bottom_frame, textvariable=self.status_var).pack(anchor=tk.W)
        
        def browse_folder(self):
            folder = filedialog.askdirectory()
            if folder:
                self.folder_var.set(folder)
        
        def update_status(self, message: str, progress: int):
            """Thread-safe status update."""
            self.root.after(0, lambda: self._update_ui(message, progress))
        
        def _update_ui(self, message: str, progress: int):
            self.status_var.set(message)
            if progress >= 0:
                self.progress['value'] = progress
        
        def update_selection_count(self):
            """Update the selection count display."""
            count = len(self.selected_urls)
            self.selection_var.set(f"Selected: {count} pages")
            self.extract_btn.config(state='normal' if count > 0 else 'disabled')
        
        def start_discovery(self):
            """Start URL discovery in background thread."""
            if self.is_running:
                return
            
            url = self.url_var.get().strip()
            if not url:
                messagebox.showerror("Error", "Please enter a website URL")
                return
            
            if not url.startswith(('http://', 'https://')):
                url = 'https://' + url
                self.url_var.set(url)
            
            self.is_running = True
            self.discover_btn.config(state='disabled')
            self.extract_btn.config(state='disabled')
            
            # Clear existing tree
            for item in self.tree.get_children():
                self.tree.delete(item)
            self.selected_urls.clear()
            self.node_states.clear()
            self.node_paths.clear()
            self.update_selection_count()
            
            def run():
                try:
                    extractor = WebsiteExtractor(callback=self.update_status)
                    urls, subdomains = extractor.discover_urls(url, max_pages=5000)
                    self.all_urls = urls
                    self.url_tree = URLTree(urls)
                    self.discovered_subdomains = subdomains
                    
                    self.root.after(0, self.populate_tree)
                    self.root.after(0, lambda: self.update_status(f"Found {len(urls)} pages. Select pages to extract.", 100))
                    
                    # Prompt about subdomains if found
                    if subdomains:
                        self.root.after(100, lambda: self.prompt_subdomains(subdomains))
                    
                except Exception as e:
                    self.root.after(0, lambda: messagebox.showerror("Error", str(e)))
                finally:
                    self.is_running = False
                    self.root.after(0, lambda: self.discover_btn.config(state='normal'))
            
            threading.Thread(target=run, daemon=True).start()
        
        def populate_tree(self):
            """Populate the tree with top-level items."""
            if not self.url_tree:
                return
            
            # Get domain as root
            if self.all_urls:
                parsed = urlparse(self.all_urls[0])
                domain = parsed.netloc
                
                # Add root node
                root_id = self.tree.insert('', 'end', text=f"{self.UNCHECKED} {domain}/", values=(len(self.all_urls),), open=True)
                self.node_states[root_id] = 'unchecked'
                self.node_paths[root_id] = ''
                
                # Add first level children
                children = self.url_tree.get_children('')
                for name, count, has_children in children:
                    child_id = self.tree.insert(
                        root_id, 'end',
                        text=f"{self.UNCHECKED} {name}/",
                        values=(count,)
                    )
                    self.node_states[child_id] = 'unchecked'
                    self.node_paths[child_id] = '/' + name
                    
                    # Add placeholder for expandable nodes
                    if has_children:
                        self.tree.insert(child_id, 'end', text='Loading...')
        
        def prompt_subdomains(self, subdomains):
            """Prompt user about discovered related subdomains."""
            subdomain_list = sorted(subdomains)
            
            msg = f"Found {len(subdomain_list)} related subdomain(s):\n\n"
            for sd in subdomain_list[:10]:  # Show max 10
                msg += f"  • {sd}\n"
            if len(subdomain_list) > 10:
                msg += f"  ... and {len(subdomain_list) - 10} more\n"
            
            msg += "\nThese may contain additional content (like documentation or standards).\n"
            msg += "Would you like to copy these URLs to add them manually?"
            
            if messagebox.askyesno("Related Subdomains Found", msg):
                # Copy to clipboard
                subdomain_text = '\n'.join(subdomain_list)
                self.root.clipboard_clear()
                self.root.clipboard_append(subdomain_text)
                
                messagebox.showinfo(
                    "Copied to Clipboard",
                    f"Subdomain URLs copied!\n\n"
                    f"You can:\n"
                    f"1. Click 'Add URLs...' to paste them, or\n"
                    f"2. Run a new discovery on each subdomain separately\n\n"
                    f"Tip: {subdomain_list[0]} might have its own sitemap with hundreds of pages."
                )
        
        def on_tree_expand(self, event):
            """Handle tree node expansion - load children lazily."""
            node_id = self.tree.focus()
            if not node_id or node_id not in self.node_paths:
                return
            
            # Check if children are just placeholders
            children = self.tree.get_children(node_id)
            if len(children) == 1 and self.tree.item(children[0], 'text') == 'Loading...':
                # Remove placeholder
                self.tree.delete(children[0])
                
                # Load actual children
                path = self.node_paths[node_id]
                child_items = self.url_tree.get_children(path)
                
                parent_state = self.node_states.get(node_id, 'unchecked')
                
                for name, count, has_children in child_items:
                    child_path = path + '/' + name
                    checkbox = self.CHECKED if parent_state == 'checked' else self.UNCHECKED
                    
                    child_id = self.tree.insert(
                        node_id, 'end',
                        text=f"{checkbox} {name}/",
                        values=(count,)
                    )
                    
                    # Inherit parent state
                    child_state = 'checked' if parent_state == 'checked' else 'unchecked'
                    self.node_states[child_id] = child_state
                    self.node_paths[child_id] = child_path
                    
                    if has_children:
                        self.tree.insert(child_id, 'end', text='Loading...')
        
        def on_tree_click(self, event):
            """Handle click on tree - toggle checkbox if clicking on checkbox area."""
            region = self.tree.identify_region(event.x, event.y)
            if region != 'tree':
                return
            
            node_id = self.tree.identify_row(event.y)
            if not node_id:
                return
            
            # Check if click is on the checkbox area (first ~20 pixels of text)
            column = self.tree.identify_column(event.x)
            if column == '#0':
                # Get the bounding box of the item
                bbox = self.tree.bbox(node_id, '#0')
                if bbox:
                    # Check if click is in the checkbox area
                    item_x = event.x - bbox[0]
                    if item_x < 40:  # Checkbox click area
                        self.toggle_node(node_id)
        
        def toggle_node(self, node_id):
            """Toggle the checkbox state of a node and its children."""
            if node_id not in self.node_states:
                return
            
            current_state = self.node_states[node_id]
            new_state = 'unchecked' if current_state == 'checked' else 'checked'
            
            self.set_node_state(node_id, new_state, propagate_down=True)
            self.update_parent_states(node_id)
            self.update_selection_count()
        
        def set_node_state(self, node_id, state, propagate_down=False):
            """Set the state of a node and optionally its children."""
            if node_id not in self.node_paths:
                return
            
            self.node_states[node_id] = state
            
            # Update display
            text = self.tree.item(node_id, 'text')
            # Replace checkbox character
            if state == 'checked':
                new_text = self.CHECKED + text[1:]
            elif state == 'partial':
                new_text = self.PARTIAL + text[1:]
            else:
                new_text = self.UNCHECKED + text[1:]
            self.tree.item(node_id, text=new_text)
            
            # Update selected URLs
            path = self.node_paths[node_id]
            urls = self.url_tree.get_urls_under_path(path)
            
            if state == 'checked':
                self.selected_urls.update(urls)
            else:
                self.selected_urls.difference_update(urls)
            
            # Propagate to children
            if propagate_down:
                for child_id in self.tree.get_children(node_id):
                    if child_id in self.node_states:
                        self.set_node_state(child_id, state, propagate_down=True)
        
        def update_parent_states(self, node_id):
            """Update parent nodes to show partial/full selection."""
            parent_id = self.tree.parent(node_id)
            if not parent_id or parent_id not in self.node_states:
                return
            
            # Check states of all siblings
            children = self.tree.get_children(parent_id)
            child_states = [self.node_states.get(c) for c in children if c in self.node_states]
            
            if all(s == 'checked' for s in child_states):
                new_state = 'checked'
            elif all(s == 'unchecked' for s in child_states):
                new_state = 'unchecked'
            else:
                new_state = 'partial'
            
            if self.node_states.get(parent_id) != new_state:
                # Update parent display without propagating down
                self.node_states[parent_id] = new_state
                text = self.tree.item(parent_id, 'text')
                if new_state == 'checked':
                    new_text = self.CHECKED + text[1:]
                elif new_state == 'partial':
                    new_text = self.PARTIAL + text[1:]
                else:
                    new_text = self.UNCHECKED + text[1:]
                self.tree.item(parent_id, text=new_text)
                
                # Continue up the tree
                self.update_parent_states(parent_id)
        
        def select_all(self):
            """Select all pages."""
            self.selected_urls = set(self.all_urls)
            for node_id in self.node_states:
                self.node_states[node_id] = 'checked'
                text = self.tree.item(node_id, 'text')
                self.tree.item(node_id, text=self.CHECKED + text[1:])
            self.update_selection_count()
        
        def select_none(self):
            """Deselect all pages."""
            self.selected_urls.clear()
            for node_id in self.node_states:
                self.node_states[node_id] = 'unchecked'
                text = self.tree.item(node_id, 'text')
                self.tree.item(node_id, text=self.UNCHECKED + text[1:])
            self.update_selection_count()
        
        def add_manual_urls(self):
            """Open dialog to add URLs manually."""
            dialog = tk.Toplevel(self.root)
            dialog.title("Add URLs Manually")
            dialog.geometry("500x400")
            dialog.transient(self.root)
            dialog.grab_set()
            
            ttk.Label(dialog, text="Enter URLs to add (one per line):").pack(anchor=tk.W, padx=10, pady=(10, 5))
            
            # Text area with scrollbar
            text_frame = ttk.Frame(dialog)
            text_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)
            
            scrollbar = ttk.Scrollbar(text_frame)
            scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
            
            text_area = tk.Text(text_frame, wrap=tk.WORD, yscrollcommand=scrollbar.set)
            text_area.pack(fill=tk.BOTH, expand=True)
            scrollbar.config(command=text_area.yview)
            
            # Hint text
            hint = "Examples:\nhttps://www.example.com/resources/\nhttps://subdomain.example.com/\nhttps://www.example.com/page1/\n\nThese URLs will be added to your selection and included in the tree."
            ttk.Label(dialog, text=hint, foreground='gray').pack(anchor=tk.W, padx=10, pady=5)
            
            # Buttons
            btn_frame = ttk.Frame(dialog)
            btn_frame.pack(fill=tk.X, padx=10, pady=10)
            
            def add_urls():
                content = text_area.get("1.0", tk.END).strip()
                if not content:
                    dialog.destroy()
                    return
                
                # Parse URLs
                new_urls = []
                for line in content.split('\n'):
                    url = line.strip()
                    if url and (url.startswith('http://') or url.startswith('https://')):
                        # Normalize URL
                        parsed = urlparse(url)
                        clean_url = f"{parsed.scheme}://{parsed.netloc}{parsed.path.rstrip('/')}"
                        if clean_url and clean_url not in self.all_urls:
                            new_urls.append(clean_url)
                
                if new_urls:
                    # Add to all_urls and selected
                    self.all_urls.extend(new_urls)
                    self.selected_urls.update(new_urls)
                    
                    # Rebuild the tree
                    self.url_tree = URLTree(self.all_urls)
                    
                    # Clear and repopulate
                    for item in self.tree.get_children():
                        self.tree.delete(item)
                    self.node_states.clear()
                    self.node_paths.clear()
                    
                    self.populate_tree()
                    
                    # Mark new URLs as selected in the tree
                    self.update_selection_count()
                    
                    messagebox.showinfo("Added", f"Added {len(new_urls)} new URLs")
                else:
                    messagebox.showwarning("No URLs", "No valid new URLs found to add")
                
                dialog.destroy()
            
            ttk.Button(btn_frame, text="Add URLs", command=add_urls).pack(side=tk.RIGHT, padx=(5, 0))
            ttk.Button(btn_frame, text="Cancel", command=dialog.destroy).pack(side=tk.RIGHT)
        
        def start_extraction(self):
            """Start extraction of selected URLs."""
            if self.is_running or not self.selected_urls:
                return
            
            folder = self.folder_var.get().strip()
            if not folder:
                messagebox.showerror("Error", "Please select an output folder")
                return
            
            self.is_running = True
            self.extract_btn.config(state='disabled')
            self.discover_btn.config(state='disabled')
            
            urls_to_extract = list(self.selected_urls)
            
            def run():
                try:
                    extractor = WebsiteExtractor(callback=self.update_status, delay=0.5)
                    result = extractor.extract_urls(urls_to_extract, folder)
                    
                    # Show completion with failure details
                    self.root.after(0, lambda: self.show_completion_dialog(result, folder))
                except Exception as e:
                    self.root.after(0, lambda: messagebox.showerror("Error", str(e)))
                finally:
                    self.is_running = False
                    self.root.after(0, lambda: self.extract_btn.config(state='normal'))
                    self.root.after(0, lambda: self.discover_btn.config(state='normal'))
            
            threading.Thread(target=run, daemon=True).start()
        
        def show_completion_dialog(self, result, folder):
            """Show completion dialog with failure breakdown."""
            failures = result.get('failures', [])
            
            if not failures:
                messagebox.showinfo("Complete", f"Successfully extracted all {result['success']} pages!")
                return
            
            # Count failure reasons
            reason_counts = {}
            for f in failures:
                reason = f['reason']
                # Simplify reason for grouping
                if '404' in reason or 'Not Found' in reason:
                    key = '404 - Page not found (removed/outdated)'
                elif '503' in reason or '429' in reason or 'rate' in reason.lower():
                    key = '503/429 - Rate limited (server busy)'
                elif 'timeout' in reason.lower():
                    key = 'Timeout - Page too slow'
                elif 'No extractable content' in reason:
                    key = 'No content - Empty or JS-only page'
                else:
                    key = reason[:50]
                reason_counts[key] = reason_counts.get(key, 0) + 1
            
            # Build message
            msg = f"Extracted: {result['success']} pages\n"
            msg += f"Failed: {result['failed']} pages\n\n"
            msg += "Failure breakdown:\n"
            for reason, count in sorted(reason_counts.items(), key=lambda x: -x[1]):
                msg += f"  • {reason}: {count}\n"
            
            # Ask if user wants to save failed URLs
            msg += f"\nSave list of failed URLs?"
            
            if messagebox.askyesno("Extraction Complete", msg):
                # Save failed URLs to file
                failed_file = Path(folder) / "_failed_urls.txt"
                with open(failed_file, 'w') as f:
                    f.write("# Failed URL extraction report\n")
                    f.write(f"# Success: {result['success']}, Failed: {result['failed']}\n\n")
                    for failure in failures:
                        f.write(f"{failure['url']}\n  Reason: {failure['reason']}\n\n")
                messagebox.showinfo("Saved", f"Failed URLs saved to:\n{failed_file}")
        
        def run(self):
            self.root.mainloop()


if __name__ == "__main__":
    if HAS_TKINTER:
        gui = ExtractorGUI()
        gui.run()
    else:
        print("Tkinter not available. Use as module:")
        print("  from website_extractor import extract_website, WebsiteExtractor")
