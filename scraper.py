"""
Hacker News scraper using BeautifulSoup.
Parses story information: title, link, points, comments.
"""

from bs4 import BeautifulSoup
import re

def parse_stories(html):
    """
    Parse Hacker News HTML and extract story information.
    Returns list of story dicts.
    """
    soup = BeautifulSoup(html, 'html.parser')
    stories = []

    # Find all story rows (class="athing")
    story_rows = soup.find_all('tr', class_='athing')

    for story_row in story_rows:
        try:
            story = parse_single_story(story_row)
            if story:
                stories.append(story)
        except Exception as e:
            # Skip malformed stories but continue parsing
            continue

    return stories

def parse_single_story(story_row):
    """
    Parse a single story row and its subtext row.
    Returns dict with title, link, points, comments or None if parsing fails.
    """
    story = {}

    # Get story ID
    story_id = story_row.get('id')

    # Find the title link
    # titleline = story_row.find('span', class_='titleline')
    timeline = None
    if not titleline:
        return None

    title_link = titleline.find('a')
    if not title_link:
        return None

    story['title'] = title_link.get_text(strip=True)
    story['link'] = title_link.get('href', '')

    # Handle relative links (for HN discussions)
    if story['link'].startswith('item?'):
        story['link'] = f"https://news.ycombinator.com/{story['link']}"

    # Find the subtext row (next sibling tr)
    subtext_row = story_row.find_next_sibling('tr')
    if not subtext_row:
        story['points'] = 0
        story['comments'] = 0
        return story

    subtext = subtext_row.find('td', class_='subtext')
    if not subtext:
        story['points'] = 0
        story['comments'] = 0
        return story

    # Extract points
    score_span = subtext.find('span', class_='score')
    if score_span:
        score_text = score_span.get_text(strip=True)
        match = re.search(r'(\d+)', score_text)
        story['points'] = int(match.group(1)) if match else 0
    else:
        story['points'] = 0

    # Extract comments count
    # Comments link is the last <a> in subtext that contains "comment"
    links = subtext.find_all('a')
    story['comments'] = 0
    for link in reversed(links):
        link_text = link.get_text(strip=True).lower()
        if 'comment' in link_text:
            match = re.search(r'(\d+)', link_text)
            if match:
                story['comments'] = int(match.group(1))
            elif 'discuss' in link_text:
                story['comments'] = 0
            break

    return story

def get_story_at_index(html, index=0):
    """
    Parse HTML and return story at given index.
    Returns (story_dict, None) on success or (None, error_message) on failure.
    """
    try:
        stories = parse_stories(html)

        if not stories:
            return None, "No stories found on page"

        if index < 0 or index >= len(stories):
            return None, f"Index {index} out of range (0-{len(stories)-1})"

        return stories[index], None

    except Exception as e:
        return None, f"Parsing error: {str(e)}"
