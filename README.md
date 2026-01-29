# Web2AI: Website & PDF Knowledge Extractor

Two Python tools with graphical interfaces for extracting website content and downloading PDF documents.

## Why Use This?

**Stop scraping. Start selecting.**

Traditional web scrapers dump everything and leave you to sort through the mess. These tools flip the script: you see the entire site structure first, select exactly what you want, and extract only that.

### See Before You Scrape

Most scrapers work blind - you write a script, run it, and hope for the best. Our Website Extractor shows you the complete site hierarchy with page counts before you extract anything. Found 2,000 pages but only need the `/documentation/` section? Check one box. Skip the `/blog/`, `/careers/`, and `/news/` sections cluttering your dataset? Uncheck them.

### Clean Content, Not HTML Soup

Scrapers give you raw HTML full of navigation menus, cookie banners, and footer links. Our tools extract **only the main content** - the actual information you came for. No parsing, no BeautifulSoup gymnastics, no regex nightmares.

### Zero Code Required

No Python scripts to write. No CSS selectors to figure out. No XPath expressions to debug. Just a visual interface: point at a website, see what's there, check boxes, click extract. Your non-technical colleagues can use this.

### Built for AI Pipelines

This isn't just a scraper - it's the first stage of a knowledge pipeline:

```
Website → [Extract] → Markdown → [Scan] → PDFs → [Your AI System]
```

Feed the output directly into Claude Projects, RAG systems, or vector databases. The markdown is clean. The PDFs are organized. The manifest tracks everything.

### Surgical Precision on PDFs

Websites link to hundreds of PDFs - whitepapers, reports, documentation, promotional fluff. The PDF Scanner finds them all, groups them by domain, and lets you cherry-pick. Download the methodology documents, skip the marketing brochures.

### Full Traceability

Every PDF download is tracked: where it came from, which pages referenced it, whether it succeeded or failed. The `manifest.json` gives you a complete audit trail - essential for research, compliance, or just remembering what you did six months later.

---

## What's Included

| File | Purpose |
|------|---------|
| `website_extractor.py` | Extracts website pages to markdown files |
| `pdf_scanner.py` | Scans markdown files for PDF links and downloads them |

## Installation

### Windows

```bash
pip install trafilatura requests beautifulsoup4
```

### macOS

```bash
pip3 install trafilatura requests beautifulsoup4
```

**Requirements:** Python 3.10+ with tkinter (included by default on most systems)

## Tool 1: Website Extractor

Discovers pages on a website and extracts the main content (removing headers, footers, sidebars, ads) to clean markdown files.

### How to Use

```bash
python website_extractor.py
```

1. Enter a website URL
2. Click **Discover Pages** - the tool finds all pages via sitemap and crawling
3. Browse the tree structure and check/uncheck sections you want
4. Select an output folder
5. Click **Extract Selected**

### Features

- Tree view of site structure with page counts
- Checkbox selection at any level (select entire sections or individual pages)
- Detects related subdomains
- Handles rate limiting with automatic retries
- Reports failures with reasons (404, empty page, etc.)
- "Add URLs..." button for manually adding pages that weren't discovered

### Output

Each page becomes a markdown file with a header containing the title and source URL, followed by the extracted content.

## Tool 2: PDF Scanner

Scans your extracted markdown files for PDF links, lets you select which ones to download, and downloads them.

### How to Use

```bash
python pdf_scanner.py
```

1. Select the folder containing your markdown files
2. Click **Scan** - finds all PDF links in the files
3. Browse PDFs grouped by domain, check/uncheck what you want
4. Select an output folder
5. Click **Download Selected**

### Features

- Groups PDFs by domain for easy selection
- Shows which markdown file each PDF link came from
- Converts arxiv.org/abs/ links to direct PDF downloads
- Deduplicates (same PDF linked multiple times = downloaded once)

### Output

- Downloaded PDF files
- `manifest.json` - a tracking file that records:
  - Which PDFs were downloaded successfully (URL, filepath, file size)
  - Which markdown files referenced each PDF
  - Any failed downloads with error reasons

## Typical Workflow

```
Website
   ↓
[Website Extractor] → Markdown files
   ↓
[PDF Scanner] → PDF files + manifest.json
   ↓
Ready for AI ingestion, RAG systems, or further processing
```

## Limitations

- **JavaScript-rendered sites** - Only extracts static HTML content
- **Login-required pages** - No authentication support
- **PDF text extraction** - Downloads PDFs but does not convert them to text (use Docling or similar for that)

## License

MIT License
