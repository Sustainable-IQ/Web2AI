"""
PDF Link Scanner
Scans markdown files for PDF URLs and downloads them.

Dependencies:
    pip install requests

Usage:
    Standalone: python pdf_scanner.py
    As module:  from pdf_scanner import PDFScanner, scan_and_download
"""

import os
import re
import json
import time
import hashlib
from pathlib import Path
from urllib.parse import urlparse, urljoin, unquote

import requests

# GUI (optional)
try:
    import tkinter as tk
    from tkinter import ttk, filedialog, messagebox
    HAS_TKINTER = True
except ImportError:
    HAS_TKINTER = False


class PDFScanner:
    """
    Scans markdown files for PDF links and downloads them.
    """
    
    # Regex patterns for finding PDF URLs
    PATTERNS = [
        # Markdown links: [text](url.pdf) or [text](url)
        r'\[(?:[^\]]*)\]\(([^)]+\.pdf(?:[?#][^)]*)?)\)',
        # Markdown links that might be PDFs (check content-type later)
        r'\[(?:[^\]]*)\]\((https?://[^)]+)\)',
        # Raw URLs ending in .pdf
        r'(https?://[^\s<>"\']+\.pdf(?:[?#][^\s<>"\']*)?)',
        # HTML href links
        r'href=["\']([^"\']+\.pdf(?:[?#][^"\']*)?)["\']',
        # Source URLs in frontmatter
        r'source:\s*(https?://[^\s]+)',
    ]
    
    def __init__(self, callback=None, timeout=30, delay=0.3):
        """
        Args:
            callback: Optional function(message, progress) for status updates
            timeout: Download timeout in seconds
            delay: Delay between downloads in seconds
        """
        self.callback = callback or (lambda msg, prog: None)
        self.timeout = timeout
        self.delay = delay
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
        })
        self._last_request_time = 0
    
    def scan_file(self, filepath: Path) -> list[dict]:
        """
        Scan a markdown file for PDF URLs.
        
        Args:
            filepath: Path to the markdown file
            
        Returns:
            List of dicts with 'url', 'source_file', 'context'
        """
        found_pdfs = []
        
        try:
            content = filepath.read_text(encoding='utf-8')
        except Exception as e:
            self.callback(f"Error reading {filepath}: {e}", -1)
            return found_pdfs
        
        # Extract base URL from frontmatter if present
        base_url = None
        source_match = re.search(r'^source:\s*(https?://[^\s]+)', content, re.MULTILINE)
        if source_match:
            base_url = source_match.group(1)
        
        # Find all potential PDF URLs
        seen_urls = set()
        
        for pattern in self.PATTERNS:
            for match in re.finditer(pattern, content, re.IGNORECASE):
                url = match.group(1)
                
                # Skip if already seen
                if url in seen_urls:
                    continue
                seen_urls.add(url)
                
                # Skip non-http URLs
                if not url.startswith(('http://', 'https://')):
                    # Try to make absolute URL from base
                    if base_url and not url.startswith('#'):
                        url = urljoin(base_url, url)
                    else:
                        continue
                
                # Get context (surrounding text)
                start = max(0, match.start() - 50)
                end = min(len(content), match.end() + 50)
                context = content[start:end].replace('\n', ' ').strip()
                
                found_pdfs.append({
                    'url': url,
                    'source_file': str(filepath),
                    'context': context,
                    'is_confirmed_pdf': url.lower().endswith('.pdf'),
                })
        
        return found_pdfs
    
    def scan_folder(self, folder: Path, extensions: list[str] = None, pdf_only: bool = True) -> list[dict]:
        """
        Scan all markdown files in a folder for PDF URLs.
        
        Args:
            folder: Path to folder containing markdown files
            extensions: File extensions to scan (default: ['.md', '.markdown', '.txt'])
            pdf_only: If True, only return URLs that are definitely PDFs
            
        Returns:
            List of dicts with PDF info
        """
        if extensions is None:
            extensions = ['.md', '.markdown', '.txt']
        
        folder = Path(folder)
        all_pdfs = []
        
        # Find all matching files
        files = []
        for ext in extensions:
            files.extend(folder.glob(f'*{ext}'))
            files.extend(folder.glob(f'**/*{ext}'))
        
        files = list(set(files))  # Remove duplicates
        total = len(files)
        
        self.callback(f"Scanning {total} files for PDF links...", 0)
        
        for i, filepath in enumerate(files):
            progress = int((i / total) * 50) if total > 0 else 0
            self.callback(f"Scanning: {filepath.name}", progress)
            
            pdfs = self.scan_file(filepath)
            all_pdfs.extend(pdfs)
        
        # Deduplicate by URL, keeping track of all source files
        unique_pdfs = {}
        for pdf in all_pdfs:
            url = pdf['url']
            
            # Convert known patterns to PDF URLs
            url = self._convert_to_pdf_url(url)
            
            if url in unique_pdfs:
                # Add source file to existing entry
                if pdf['source_file'] not in unique_pdfs[url]['source_files']:
                    unique_pdfs[url]['source_files'].append(pdf['source_file'])
            else:
                is_pdf = self._is_likely_pdf(url)
                
                # Skip non-PDFs if pdf_only mode
                if pdf_only and not is_pdf:
                    continue
                
                unique_pdfs[url] = {
                    'url': url,
                    'source_files': [pdf['source_file']],
                    'context': pdf['context'],
                    'is_confirmed_pdf': is_pdf,
                }
        
        result = list(unique_pdfs.values())
        self.callback(f"Found {len(result)} unique PDF URLs in {total} files", 50)
        
        return result
    
    def _convert_to_pdf_url(self, url: str) -> str:
        """Convert known URL patterns to direct PDF URLs."""
        # arxiv.org/abs/XXXX -> arxiv.org/pdf/XXXX.pdf
        if 'arxiv.org/abs/' in url:
            return url.replace('/abs/', '/pdf/') + '.pdf'
        
        # Add more conversions as needed
        # e.g., ResearchGate, IEEE, etc.
        
        return url
    
    def _is_likely_pdf(self, url: str) -> bool:
        """Check if URL is likely a PDF."""
        url_lower = url.lower()
        
        # Direct PDF extension
        if url_lower.endswith('.pdf'):
            return True
        
        # Known PDF hosting patterns
        pdf_patterns = [
            '/pdf/',
            '/pdfs/',
            'download/pdf',
            'downloadpdf',
            '.pdf?',
            '/document/',
            '/files/',
        ]
        
        if any(pattern in url_lower for pattern in pdf_patterns):
            return True
        
        return False
    
    def _get_filename_from_url(self, url: str, response: requests.Response = None) -> str:
        """Extract a good filename from URL or response headers."""
        # Try content-disposition header first
        if response:
            cd = response.headers.get('content-disposition', '')
            if 'filename=' in cd:
                match = re.search(r'filename[*]?=["\']?([^"\';\n]+)', cd)
                if match:
                    return unquote(match.group(1).strip())
        
        # Extract from URL path
        parsed = urlparse(url)
        path = unquote(parsed.path)
        filename = os.path.basename(path)
        
        # Clean up filename
        if filename and '.' in filename:
            # Remove query params that got included
            filename = filename.split('?')[0].split('#')[0]
            return filename
        
        # Generate hash-based filename as fallback
        url_hash = hashlib.md5(url.encode()).hexdigest()[:8]
        return f"document_{url_hash}.pdf"
    
    def download_pdf(self, url: str, output_dir: Path) -> dict:
        """
        Download a single PDF.
        
        Args:
            url: URL of the PDF
            output_dir: Directory to save the PDF
            
        Returns:
            Dict with 'success', 'filepath', 'error', 'size'
        """
        # Rate limiting
        elapsed = time.time() - self._last_request_time
        if elapsed < self.delay:
            time.sleep(self.delay - elapsed)
        
        try:
            self._last_request_time = time.time()
            
            # Use stream to check headers before downloading full file
            response = self.session.get(url, timeout=self.timeout, stream=True)
            response.raise_for_status()
            
            # Check content type
            content_type = response.headers.get('content-type', '').lower()
            if 'pdf' not in content_type and not url.lower().endswith('.pdf'):
                return {
                    'success': False,
                    'url': url,
                    'filepath': None,
                    'error': f'Not a PDF (content-type: {content_type})',
                    'size': 0,
                }
            
            # Get filename
            filename = self._get_filename_from_url(url, response)
            filepath = output_dir / filename
            
            # Handle duplicate filenames
            counter = 1
            original_stem = filepath.stem
            while filepath.exists():
                filepath = output_dir / f"{original_stem}_{counter}{filepath.suffix}"
                counter += 1
            
            # Download content
            content = response.content
            filepath.write_bytes(content)
            
            return {
                'success': True,
                'url': url,
                'filepath': str(filepath),
                'error': None,
                'size': len(content),
            }
            
        except requests.exceptions.HTTPError as e:
            status = e.response.status_code if e.response is not None else 0
            return {
                'success': False,
                'url': url,
                'filepath': None,
                'error': f'HTTP {status}',
                'size': 0,
            }
        except requests.exceptions.Timeout:
            return {
                'success': False,
                'url': url,
                'filepath': None,
                'error': 'Timeout',
                'size': 0,
            }
        except Exception as e:
            return {
                'success': False,
                'url': url,
                'filepath': None,
                'error': str(e),
                'size': 0,
            }
    
    def download_all(self, pdf_list: list[dict], output_dir: Path) -> dict:
        """
        Download all PDFs from a list.
        
        Args:
            pdf_list: List of dicts from scan_folder()
            output_dir: Directory to save PDFs
            
        Returns:
            Dict with 'success', 'failed', 'total', 'manifest', 'failures'
        """
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        
        total = len(pdf_list)
        success = 0
        failed = 0
        manifest = []
        failures = []
        
        for i, pdf_info in enumerate(pdf_list):
            url = pdf_info['url']
            progress = 50 + int((i / total) * 50) if total > 0 else 100
            self.callback(f"Downloading ({i+1}/{total}): {url[:60]}...", progress)
            
            result = self.download_pdf(url, output_dir)
            
            if result['success']:
                success += 1
                manifest.append({
                    'url': url,
                    'filepath': result['filepath'],
                    'size': result['size'],
                    'source_files': pdf_info.get('source_files', []),
                    'context': pdf_info.get('context', ''),
                })
            else:
                failed += 1
                failures.append({
                    'url': url,
                    'error': result['error'],
                    'source_files': pdf_info.get('source_files', []),
                })
        
        self.callback(f"Complete! {success} downloaded, {failed} failed", 100)
        
        return {
            'success': success,
            'failed': failed,
            'total': total,
            'manifest': manifest,
            'failures': failures,
        }
    
    def scan_and_download(
        self, 
        input_folder: str, 
        output_folder: str,
        save_manifest: bool = True
    ) -> dict:
        """
        Convenience method: scan folder and download all PDFs.
        
        Args:
            input_folder: Folder containing markdown files
            output_folder: Folder to save PDFs
            save_manifest: Whether to save manifest.json
            
        Returns:
            Combined results dict
        """
        input_path = Path(input_folder)
        output_path = Path(output_folder)
        
        # Scan for PDFs
        pdf_list = self.scan_folder(input_path)
        
        if not pdf_list:
            self.callback("No PDF links found!", 100)
            return {
                'scanned_files': 0,
                'pdf_links_found': 0,
                'success': 0,
                'failed': 0,
                'manifest': [],
                'failures': [],
            }
        
        # Download all
        result = self.download_all(pdf_list, output_path)
        
        # Save manifest
        if save_manifest and result['manifest']:
            manifest_path = output_path / 'manifest.json'
            with open(manifest_path, 'w', encoding='utf-8') as f:
                json.dump({
                    'downloaded': result['manifest'],
                    'failed': result['failures'],
                    'summary': {
                        'total_links': result['total'],
                        'downloaded': result['success'],
                        'failed': result['failed'],
                    }
                }, f, indent=2)
            self.callback(f"Manifest saved to {manifest_path}", 100)
        
        return result


# === Module-level convenience function ===
def scan_and_download(input_folder: str, output_folder: str, callback=None) -> dict:
    """Convenience function for programmatic use."""
    scanner = PDFScanner(callback=callback)
    return scanner.scan_and_download(input_folder, output_folder)


# === GUI ===
if HAS_TKINTER:
    import threading
    
    class PDFScannerGUI:
        """Tkinter GUI for PDF scanner with tree selection."""
        
        CHECKED = '☑'
        UNCHECKED = '☐'
        PARTIAL = '▣'
        
        def __init__(self):
            self.root = tk.Tk()
            self.root.title("PDF Link Scanner")
            self.root.geometry("750x600")
            self.root.minsize(600, 500)
            
            self.scanner = None
            self.pdf_list = []
            self.selected_pdfs = set()  # URLs of selected PDFs
            self.node_states = {}  # node_id -> state
            self.node_data = {}    # node_id -> {'type': 'domain'|'pdf', 'url': ..., 'domain': ...}
            self.is_running = False
            
            self.setup_ui()
        
        def setup_ui(self):
            main = ttk.Frame(self.root, padding="10")
            main.pack(fill=tk.BOTH, expand=True)
            
            # === Input folder ===
            input_frame = ttk.LabelFrame(main, text="Input Folder (Markdown files)", padding="5")
            input_frame.pack(fill=tk.X, pady=(0, 10))
            
            self.input_var = tk.StringVar()
            ttk.Entry(input_frame, textvariable=self.input_var, width=50).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 10))
            ttk.Button(input_frame, text="Browse", command=self.browse_input).pack(side=tk.RIGHT, padx=(0, 5))
            self.scan_btn = ttk.Button(input_frame, text="Scan", command=self.start_scan)
            self.scan_btn.pack(side=tk.RIGHT)
            
            # === Tree view for PDF selection ===
            tree_frame = ttk.LabelFrame(main, text="Found PDFs (click checkbox to select)", padding="5")
            tree_frame.pack(fill=tk.BOTH, expand=True, pady=(0, 10))
            
            # Treeview with scrollbars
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
            
            # Configure columns
            self.tree['columns'] = ('count', 'source')
            self.tree.column('#0', width=400, minwidth=200)
            self.tree.column('count', width=60, minwidth=50, anchor='center')
            self.tree.column('source', width=200, minwidth=100)
            self.tree.heading('#0', text='Domain / PDF')
            self.tree.heading('count', text='Count')
            self.tree.heading('source', text='Source File')
            
            # Bind click
            self.tree.bind('<Button-1>', self.on_tree_click)
            
            # === Output folder ===
            output_frame = ttk.LabelFrame(main, text="Output Folder (PDFs)", padding="5")
            output_frame.pack(fill=tk.X, pady=(0, 10))
            
            self.output_var = tk.StringVar()
            ttk.Entry(output_frame, textvariable=self.output_var, width=50).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 10))
            ttk.Button(output_frame, text="Browse", command=self.browse_output).pack(side=tk.RIGHT)
            
            # === Action buttons ===
            action_frame = ttk.Frame(main)
            action_frame.pack(fill=tk.X, pady=(0, 10))
            
            # Selection count
            self.count_var = tk.StringVar(value="Selected: 0 PDFs")
            ttk.Label(action_frame, textvariable=self.count_var, font=('TkDefaultFont', 10, 'bold')).pack(side=tk.LEFT)
            
            # Quick select buttons
            ttk.Button(action_frame, text="Select All", command=self.select_all).pack(side=tk.LEFT, padx=(20, 5))
            ttk.Button(action_frame, text="Select None", command=self.select_none).pack(side=tk.LEFT, padx=(0, 20))
            
            # Download button
            self.download_btn = ttk.Button(action_frame, text="Download Selected", command=self.start_download, state='disabled')
            self.download_btn.pack(side=tk.RIGHT)
            
            # === Progress ===
            self.progress = ttk.Progressbar(main, mode='determinate')
            self.progress.pack(fill=tk.X, pady=(0, 5))
            
            self.status_var = tk.StringVar(value="Select input folder and click 'Scan'")
            ttk.Label(main, textvariable=self.status_var).pack(anchor=tk.W)
        
        def browse_input(self):
            folder = filedialog.askdirectory()
            if folder:
                self.input_var.set(folder)
        
        def browse_output(self):
            folder = filedialog.askdirectory()
            if folder:
                self.output_var.set(folder)
        
        def update_status(self, message: str, progress: int):
            self.root.after(0, lambda: self._update_ui(message, progress))
        
        def _update_ui(self, message: str, progress: int):
            self.status_var.set(message)
            if progress >= 0:
                self.progress['value'] = progress
        
        def update_selection_count(self):
            count = len(self.selected_pdfs)
            self.count_var.set(f"Selected: {count} PDFs")
            self.download_btn.config(state='normal' if count > 0 else 'disabled')
        
        def start_scan(self):
            if self.is_running:
                return
            
            input_folder = self.input_var.get().strip()
            if not input_folder:
                messagebox.showerror("Error", "Please select an input folder")
                return
            
            if not os.path.isdir(input_folder):
                messagebox.showerror("Error", "Input folder does not exist")
                return
            
            self.is_running = True
            self.scan_btn.config(state='disabled')
            self.download_btn.config(state='disabled')
            
            # Clear existing
            for item in self.tree.get_children():
                self.tree.delete(item)
            self.pdf_list = []
            self.selected_pdfs.clear()
            self.node_states.clear()
            self.node_data.clear()
            self.update_selection_count()
            
            def run():
                try:
                    scanner = PDFScanner(callback=self.update_status)
                    self.pdf_list = scanner.scan_folder(Path(input_folder), pdf_only=True)
                    
                    self.root.after(0, self.populate_tree)
                    
                except Exception as e:
                    self.root.after(0, lambda: messagebox.showerror("Error", str(e)))
                finally:
                    self.is_running = False
                    self.root.after(0, lambda: self.scan_btn.config(state='normal'))
            
            threading.Thread(target=run, daemon=True).start()
        
        def populate_tree(self):
            """Populate tree grouped by domain."""
            if not self.pdf_list:
                self.update_status("No PDF links found!", 100)
                return
            
            # Group by domain
            by_domain = {}
            for pdf in self.pdf_list:
                url = pdf['url']
                parsed = urlparse(url)
                domain = parsed.netloc
                
                if domain not in by_domain:
                    by_domain[domain] = []
                by_domain[domain].append(pdf)
            
            # Add to tree
            for domain in sorted(by_domain.keys()):
                pdfs = by_domain[domain]
                
                # Add domain node
                domain_id = self.tree.insert(
                    '', 'end',
                    text=f"{self.UNCHECKED} {domain}",
                    values=(len(pdfs), ''),
                    open=False
                )
                self.node_states[domain_id] = 'unchecked'
                self.node_data[domain_id] = {'type': 'domain', 'domain': domain}
                
                # Add PDF nodes under domain
                for pdf in pdfs:
                    url = pdf['url']
                    # Get filename from URL
                    filename = os.path.basename(urlparse(url).path) or url[-50:]
                    source = os.path.basename(pdf['source_files'][0]) if pdf['source_files'] else ''
                    
                    pdf_id = self.tree.insert(
                        domain_id, 'end',
                        text=f"{self.UNCHECKED} {filename}",
                        values=('', source)
                    )
                    self.node_states[pdf_id] = 'unchecked'
                    self.node_data[pdf_id] = {'type': 'pdf', 'url': url, 'domain': domain}
            
            total = len(self.pdf_list)
            domains = len(by_domain)
            self.update_status(f"Found {total} PDFs from {domains} domains. Select and download.", 100)
        
        def on_tree_click(self, event):
            """Handle click on tree - toggle checkbox."""
            region = self.tree.identify_region(event.x, event.y)
            if region != 'tree':
                return
            
            node_id = self.tree.identify_row(event.y)
            if not node_id or node_id not in self.node_data:
                return
            
            # Check if click is on checkbox area
            column = self.tree.identify_column(event.x)
            if column == '#0':
                bbox = self.tree.bbox(node_id, '#0')
                if bbox:
                    item_x = event.x - bbox[0]
                    if item_x < 40:
                        self.toggle_node(node_id)
        
        def toggle_node(self, node_id):
            """Toggle checkbox state."""
            if node_id not in self.node_states:
                return
            
            current = self.node_states[node_id]
            new_state = 'unchecked' if current == 'checked' else 'checked'
            
            self.set_node_state(node_id, new_state, propagate_down=True)
            self.update_parent_state(node_id)
            self.update_selection_count()
        
        def set_node_state(self, node_id, state, propagate_down=False):
            """Set node state and update display."""
            if node_id not in self.node_data:
                return
            
            self.node_states[node_id] = state
            data = self.node_data[node_id]
            
            # Update display
            text = self.tree.item(node_id, 'text')
            if state == 'checked':
                new_text = self.CHECKED + text[1:]
            elif state == 'partial':
                new_text = self.PARTIAL + text[1:]
            else:
                new_text = self.UNCHECKED + text[1:]
            self.tree.item(node_id, text=new_text)
            
            # Update selected set
            if data['type'] == 'pdf':
                if state == 'checked':
                    self.selected_pdfs.add(data['url'])
                else:
                    self.selected_pdfs.discard(data['url'])
            
            # Propagate to children
            if propagate_down:
                for child_id in self.tree.get_children(node_id):
                    if child_id in self.node_states:
                        self.set_node_state(child_id, state, propagate_down=True)
        
        def update_parent_state(self, node_id):
            """Update parent node state based on children."""
            parent_id = self.tree.parent(node_id)
            if not parent_id or parent_id not in self.node_states:
                return
            
            children = self.tree.get_children(parent_id)
            child_states = [self.node_states.get(c) for c in children if c in self.node_states]
            
            if all(s == 'checked' for s in child_states):
                new_state = 'checked'
            elif all(s == 'unchecked' for s in child_states):
                new_state = 'unchecked'
            else:
                new_state = 'partial'
            
            if self.node_states.get(parent_id) != new_state:
                self.node_states[parent_id] = new_state
                text = self.tree.item(parent_id, 'text')
                if new_state == 'checked':
                    new_text = self.CHECKED + text[1:]
                elif new_state == 'partial':
                    new_text = self.PARTIAL + text[1:]
                else:
                    new_text = self.UNCHECKED + text[1:]
                self.tree.item(parent_id, text=new_text)
        
        def select_all(self):
            """Select all PDFs."""
            for pdf in self.pdf_list:
                self.selected_pdfs.add(pdf['url'])
            
            for node_id in self.node_states:
                self.node_states[node_id] = 'checked'
                text = self.tree.item(node_id, 'text')
                self.tree.item(node_id, text=self.CHECKED + text[1:])
            
            self.update_selection_count()
        
        def select_none(self):
            """Deselect all PDFs."""
            self.selected_pdfs.clear()
            
            for node_id in self.node_states:
                self.node_states[node_id] = 'unchecked'
                text = self.tree.item(node_id, 'text')
                self.tree.item(node_id, text=self.UNCHECKED + text[1:])
            
            self.update_selection_count()
        
        def start_download(self):
            if self.is_running or not self.selected_pdfs:
                return
            
            output_folder = self.output_var.get().strip()
            if not output_folder:
                messagebox.showerror("Error", "Please select an output folder")
                return
            
            self.is_running = True
            self.scan_btn.config(state='disabled')
            self.download_btn.config(state='disabled')
            
            # Filter pdf_list to only selected
            selected_list = [p for p in self.pdf_list if p['url'] in self.selected_pdfs]
            
            def run():
                try:
                    scanner = PDFScanner(callback=self.update_status, delay=0.5)
                    result = scanner.download_all(selected_list, Path(output_folder))
                    
                    # Save manifest
                    manifest_path = Path(output_folder) / 'manifest.json'
                    with open(manifest_path, 'w', encoding='utf-8') as f:
                        json.dump({
                            'downloaded': result['manifest'],
                            'failed': result['failures'],
                            'summary': {
                                'total_selected': len(selected_list),
                                'downloaded': result['success'],
                                'failed': result['failed'],
                            }
                        }, f, indent=2)
                    
                    self.root.after(0, lambda: self.show_completion(result, output_folder))
                    
                except Exception as e:
                    self.root.after(0, lambda: messagebox.showerror("Error", str(e)))
                finally:
                    self.is_running = False
                    self.root.after(0, lambda: self.scan_btn.config(state='normal'))
                    self.root.after(0, lambda: self.download_btn.config(state='normal'))
            
            threading.Thread(target=run, daemon=True).start()
        
        def show_completion(self, result, output_folder):
            msg = f"Downloaded: {result['success']} PDFs\n"
            msg += f"Failed: {result['failed']}\n\n"
            
            # Calculate total size
            total_size = sum(m['size'] for m in result['manifest'])
            if total_size > 1024*1024:
                size_str = f"{total_size / (1024*1024):.1f} MB"
            else:
                size_str = f"{total_size / 1024:.1f} KB"
            msg += f"Total size: {size_str}\n\n"
            
            if result['failures']:
                msg += "Failed downloads:\n"
                for f in result['failures'][:5]:
                    url = f['url']
                    filename = os.path.basename(urlparse(url).path) or url[-40:]
                    msg += f"  • {filename}: {f['error']}\n"
                if len(result['failures']) > 5:
                    msg += f"  ... and {len(result['failures']) - 5} more\n"
            
            msg += f"\nManifest saved to:\n{output_folder}/manifest.json"
            
            messagebox.showinfo("Download Complete", msg)
        
        def run(self):
            self.root.mainloop()


if __name__ == "__main__":
    if HAS_TKINTER:
        gui = PDFScannerGUI()
        gui.run()
    else:
        print("Tkinter not available. Use as module:")
        print("  from pdf_scanner import scan_and_download")
        print("  result = scan_and_download('./markdown_files', './pdfs')")
