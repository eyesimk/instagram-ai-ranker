from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.common.action_chains import ActionChains
from selenium.common.exceptions import (
    TimeoutException,
    NoSuchElementException,
    ElementClickInterceptedException,
    SessionNotCreatedException,
)
from webdriver_manager.chrome import ChromeDriverManager
import time
import pandas as pd
from tqdm import tqdm
import re
import random
import os
import requests
import numpy as np
from PIL import Image, ImageFilter
import mediapipe as mp
import emoji
from datetime import datetime

# -------------------------- CONFIG --------------------------
SCROLL_PAUSE = 5.0               # Time to wait after scrolling modal
POST_LIMIT_PER_PROFILE = 20      # Max posts to collect per profile
MAX_FOLLOWING_TO_PROCESS = 50   # Max profile URLs to collect
PROFILE_PATH = "/Users/eren/insta_scraper_profile"  # Chrome profile directory
TARGET_PROFILE = "viralif.agency"  # Target Instagram profile

# Ensure profile directory exists
if not os.path.exists(PROFILE_PATH):
    os.makedirs(PROFILE_PATH)
    print(f"Created profile directory: {PROFILE_PATH}")

print("CHECKPOINT 0: Imports loaded")

# ----------------------- Chrome Setup -----------------------
options = webdriver.ChromeOptions()
options.add_argument("--start-maximized")
options.add_argument("--disable-notifications")
options.add_argument(f"user-data-dir={PROFILE_PATH}")
# options.add_argument("--headless")  # Uncomment for headless mode

try:
    driver = webdriver.Chrome(service=Service(ChromeDriverManager().install()), options=options)
    wait = WebDriverWait(driver, 20)
    print("CHECKPOINT 1: Chrome driver launched")
except SessionNotCreatedException as e:
    print(f"Failed to create Chrome session: {e}")
    print("Ensure Chrome is installed and matches Chromedriver version.")
    exit(1)

# ------------------- Manual Login -------------------------
driver.get("https://www.instagram.com/")
print("CHECKPOINT 2: Opened Instagram home")
print("Please log in manually in the browser window (you have 60 seconds)…")
time.sleep(2)  # Adjust if login takes longer

# ------------------- Go to Target Profile -----------------
driver.get(f"https://www.instagram.com/{TARGET_PROFILE}/")
print(f"CHECKPOINT 3: Navigated to {TARGET_PROFILE}")
time.sleep(5)

# ------------------- Open Following Modal -----------------
def open_following_modal():
    """Opens the 'Following' modal and returns the modal element."""
    try:
        following_link = wait.until(
            EC.element_to_be_clickable(
                (By.XPATH, "//a[contains(@href, '/following/')] | //div[contains(text(), 'Following')] | //span[contains(text(), 'Following')]")
            )
        )
        following_link.click()
        modal = wait.until(EC.presence_of_element_located((By.XPATH, "//div[@role='dialog']")))
        print("CHECKPOINT 4: Following modal opened")
        return modal
    except TimeoutException:
        print("Error: Could not open following modal.")
        driver.quit()
        exit(1)

modal = open_following_modal()
time.sleep(3)  # Wait for modal content to load

# ------------------- Scroll & Collect Profile URLs ------------
def scroll_modal_and_collect_urls(modal, max_urls=MAX_FOLLOWING_TO_PROCESS):
    """Scrolls the modal and returns a list of cleaned profile URLs."""
    profile_urls = set()

    # Wait for profile links
    try:
        wait.until(EC.presence_of_element_located((By.XPATH, ".//a[contains(@class, '_a6hd')]")))
        print("CHECKPOINT 4.1: Profile links detected in modal")
    except TimeoutException:
        print("Error: No profile links found in modal. Saving modal HTML for inspection.")
        modal_html = modal.get_attribute("outerHTML")
        with open("modal_debug.html", "w", encoding="utf-8") as f:
            f.write(modal_html)
        print("Saved modal HTML to modal_debug.html")
        driver.quit()
        exit(1)

    # Find scrollable container
    scroll_box = None
    for xpath in [
        ".//div[contains(@class, 'x6nl9eh') and contains(@class, 'x1a5l9x9') and contains(@class, 'x7vuprf')]",  # Primary
        ".//div[contains(@class, 'x6nl9eh')]",  # Fallback
        ".//div[contains(@class, 'x1lliihq')]",  # Fallback
    ]:
        try:
            scroll_box = modal.find_element(By.XPATH, xpath)
            print(f"CHECKPOINT 4.2: Found scrollable container with XPath: {xpath}")
            break
        except NoSuchElementException:
            continue

    if not scroll_box:
        print("Error: Could not find scrollable container. Saving modal HTML for inspection.")
        modal_html = modal.get_attribute("outerHTML")
        with open("modal_debug.html", "w", encoding="utf-8") as f:
            f.write(modal_html)
        print("Saved modal HTML to modal_debug.html")
        driver.quit()
        exit(1)

    last_height = driver.execute_script("return arguments[0].scrollHeight", scroll_box)

    while len(profile_urls) < max_urls:
        links = scroll_box.find_elements(By.XPATH, ".//a[contains(@class, '_a6hd')]")
        print(f"DEBUG: Found {len(links)} profile links in current view")

        for a in links:
            href = a.get_attribute("href")
            if not href:
                continue

            print(f"DEBUG: Found href: {href}")

            # Clean href
            cleaned_href = href.split("?")[0].rstrip("/")

            # Filter valid profile URLs
            if (cleaned_href and
                TARGET_PROFILE not in cleaned_href and
                cleaned_href not in ['', '/p', '/reel', '/explore'] and
                re.match(r'^https://www\.instagram\.com/[a-zA-Z0-9_.]+$', cleaned_href)):
                profile_urls.add(cleaned_href)
                print(f"DEBUG: Collected valid profile URL: {cleaned_href}")
            else:
                print(f"DEBUG: Skipped invalid href: '{cleaned_href}' from href {href}")

        # Scroll down
        driver.execute_script("arguments[0].scrollTop = arguments[0].scrollHeight", scroll_box)
        time.sleep(SCROLL_PAUSE)

        # Check if more content loaded
        new_height = driver.execute_script("return arguments[0].scrollHeight", scroll_box)
        if new_height == last_height:
            print("DEBUG: Reached end of modal (no more content loading)")
            break
        last_height = new_height

    print(f"Collected {len(profile_urls)} unique valid profile URLs.")
    return list(profile_urls)

profile_urls = scroll_modal_and_collect_urls(modal, MAX_FOLLOWING_TO_PROCESS)

# ------------------- Close Modal ----------------------
print("CHECKPOINT 5: Closing modal")
try:
    ActionChains(driver).move_by_offset(10, 10).click().perform()
    time.sleep(2)
except Exception as e:
    print(f"Warning: Failed to click outside modal: {e}. Trying Escape key.")
    ActionChains(driver).send_keys(Keys.ESCAPE).perform()
    time.sleep(2)

# ------------------- Helper: Normalize Likes ---------------
def normalize_likes(likes_str):
    """Converts '1,234 likes' or '1.2M likes' to integer."""
    if not likes_str or likes_str == "":
        return 0
    likes_str = likes_str.replace(",", "").strip()
    multiplier = 1
    if "K" in likes_str.upper():
        multiplier = 1_000
    elif "M" in likes_str.upper():
        multiplier = 1_000_000
    num = re.sub(r"[^\d.]", "", likes_str.split()[0])
    try:
        return int(float(num) * multiplier)
    except ValueError:
        return 0

# ------------------- Helper: Get Follower Count ------------
def get_follower_count(username):
    """Fetches the follower count for a given username."""
    try:
        # Check if profile is private
        private_indicator = driver.find_elements(
            By.XPATH, "//span[contains(text(), 'This account is private')]"
        )
        if private_indicator:
            print(f"@{username}: Private profile, follower count unavailable.")
            return 0, "Private profile"

        # Try multiple selectors for follower count
        selectors = [
            (By.XPATH, "//span[contains(@class, 'x5n08af') and contains(@class, 'x1s688f')][@title]"),  # From provided HTML
            (By.XPATH, "//a[contains(@href, '/followers/')]/span[@title]"),  # Previous selector
            (By.XPATH, "//span[contains(@class, '_ac2a')]"),  # Common class for follower count
            (By.CSS_SELECTOR, "a[href*='/followers/'] span"),  # Fallback CSS selector
        ]

        for selector_type, selector in selectors:
            try:
                elem = wait.until(EC.presence_of_element_located((selector_type, selector)))
                raw_count = elem.get_attribute("title") or elem.text
                if raw_count:
                    normalized_count = normalize_likes(raw_count)  # Reuse normalize_likes for consistency
                    if normalized_count > 0:
                        print(f"@{username}: Fetched {normalized_count} followers (raw: {raw_count}).")
                        return normalized_count, "Success"
            except (TimeoutException, NoSuchElementException):
                continue

        print(f"@{username}: Follower count not found with any selector.")
        return 0, "Selector not found"

    except Exception as e:
        print(f"@{username}: Error fetching follower count: {e}")
        return 0, f"Error: {str(e)}"

# ------------------- Initialize ML Models -------------------
# Initialize MediaPipe for pose and face detection
mp_pose = mp.solutions.pose
mp_face = mp.solutions.face_detection
pose_detector = mp_pose.Pose(static_image_mode=True, min_detection_confidence=0.5)
face_detector = mp_face.FaceDetection(min_detection_confidence=0.5)

# ------------------- Helper: Image Processing ---------------
def get_pose_keypoints(image_path):
    """Count pose keypoints using MediaPipe."""
    try:
        image = Image.open(image_path).convert("RGB")
        image_np = np.array(image)
        results = pose_detector.process(image_np)
        if results.pose_landmarks:
            return len(results.pose_landmarks.landmark)  # Count keypoints
        return 0
    except Exception as e:
        print(f"Pose detection failed for {image_path}: {e}")
        return 0

def get_aesthetic_score(image_path):
    """Compute simple aesthetic score based on sharpness and contrast."""
    try:
        image = Image.open(image_path).convert("RGB")
        # Sharpness: Apply edge detection and compute mean intensity
        sharpness = np.mean(np.array(image.filter(ImageFilter.FIND_EDGES)))
        # Contrast: Compute standard deviation of pixel intensities
        contrast = np.std(np.array(image))
        # Simple heuristic: Higher sharpness and contrast = higher aesthetics
        return sharpness * 0.5 + contrast * 0.5
    except Exception as e:
        print(f"Aesthetic score failed for {image_path}: {e}")
        return 0.0

def get_face_count(image_path):
    """Count faces using MediaPipe."""
    try:
        image = Image.open(image_path).convert("RGB")
        image_np = np.array(image)
        results = face_detector.process(image_np)
        if results.detections:
            return len(results.detections)
        return 0
    except Exception as e:
        print(f"Face detection failed for {image_path}: {e}")
        return 0

def get_color_stats(image_path):
    """Compute mean RGB and color histogram."""
    try:
        image = Image.open(image_path).convert("RGB")
        image_np = np.array(image)
        # Mean RGB
        mean_rgb = np.mean(image_np, axis=(0, 1)).tolist()
        # Color histogram (8x8x8 bins for RGB)
        histogram = np.histogramdd(image_np.reshape(-1, 3), bins=8, range=((0, 255), (0, 255), (0, 255)))[0].flatten()
        return ",".join(map(str, mean_rgb)), ",".join(map(str, histogram))
    except Exception as e:
        print(f"Color stats failed for {image_path}: {e}")
        return ",".join(["0"] * 3), ",".join(["0"] * 512)

# ------------------- Helper: Caption Processing ------------
def get_caption_stats(caption):
    """Compute caption length, hashtag count, and emoji count."""
    try:
        # Caption length (word count)
        caption_length = len(caption.split())
        # Hashtag count
        hashtag_count = len(re.findall(r'#\w+', caption))
        # Emoji count
        emoji_count = len(emoji.emoji_list(caption))
        return caption_length, hashtag_count, emoji_count
    except Exception as e:
        print(f"Caption stats failed: {e}")
        return 0, 0, 0

# ------------------- Scrape Posts from Profile ------------
def scrape_posts_from_profile(profile_url, limit=POST_LIMIT_PER_PROFILE):
    username = profile_url.rstrip("/").split("/")[-1]
    driver.get(profile_url)
    time.sleep(random.uniform(4, 6))  # Increased delay to avoid rate limits

    # Get follower count
    follower_count, follower_fetch_status = get_follower_count(username)

    # Check if follower count is between 10,000 and 50,000
    if not (10000 <= follower_count <= 100000):
        reason = (
            "Private profile or fetch failed" if follower_count == 0
            else f"Follower count {follower_count} outside range 10,000–50,000"
        )
        print(f"⏭️ Skipping @{username}: {reason}")
        return []

    posts_data = []
    post_urls = set()
    scroll_count = 10  # Maximum scrolls to ensure 20 posts

    # Scroll profile until 20 posts or no more posts
    last_height = driver.execute_script("return document.body.scrollHeight")
    while len(post_urls) < limit:
        print(f"Scroll {len(post_urls) + 1}/{limit} for {profile_url}")
        posts = driver.find_elements(By.XPATH, "//a[contains(@href, '/p/')]")

        for post in posts:
            href = post.get_attribute("href")
            if href in post_urls or len(post_urls) >= limit:
                continue

            try:
                ActionChains(driver).move_to_element(post).perform()
                time.sleep(1)
                post.find_element(By.XPATH, './/svg[@aria-label="Reels"]')
                print(f"DEBUG: Skipped reel: {href}")
                continue
            except NoSuchElementException:
                post_type = "photo"

            try:
                spans = post.find_elements(By.XPATH, './/span[contains(@class, "html-span")]')
                likes = spans[0].text if spans else ""
                print(f"📸 Hovered: {href} | 👍 {likes}")
            except:
                likes = ""
                print("⚠️ Overlay failed")

            post_urls.add(href)
            posts_data.append({
                "username": username,
                "post_url": href,
                "likes": normalize_likes(likes),
                "raw_likes": likes,
                "caption": "",
                "date": "",
                "post_type": post_type,
                "follower_count": follower_count,
                "like_follower_ratio": 0,
                "follower_fetch_status": follower_fetch_status,
                "image_path": "",
                "pose_keypoints": 0,
                "aesthetic_score": 0.0,
                "face_count": 0,
                "color_mean_rgb": "",
                "color_histogram": "",
                "caption_length": 0,
                "hashtag_count": 0,
                "emoji_count": 0,
                "post_hour": 0
            })

        if len(post_urls) >= limit:
            break

        driver.execute_script("window.scrollTo(0, document.body.scrollHeight);")
        time.sleep(SCROLL_PAUSE)
        new_height = driver.execute_script("return document.body.scrollHeight")
        if new_height == last_height:
            print(f"DEBUG: No more posts loaded for {profile_url}. Collected {len(post_urls)} posts.")
            break
        last_height = new_height

    if len(post_urls) < limit:
        print(f"Only {len(post_urls)} posts available for {profile_url} (target: {limit})")

    # Scrape post details
    for i, post_data in enumerate(posts_data):
        print(f"Scraping post {i+1}/{len(posts_data)}: {post_data['post_url']}")
        driver.execute_script("window.open(arguments[0]);", post_data["post_url"])
        driver.switch_to.window(driver.window_handles[-1])
        time.sleep(random.uniform(2, 4))

        try:
            caption_elem = wait.until(
                EC.presence_of_element_located(
                    (By.XPATH, "//h1[contains(@class, '_ap3a')] | //span[contains(@class, '_aacl') and contains(@class, '_aacx')]")
                )
            )
            post_data["caption"] = caption_elem.text.strip()
            print(f"Caption found: {post_data['caption'][:50]}...")
        except TimeoutException:
            post_data["caption"] = ""
            print("Caption not found")

        try:
            time_elem = driver.find_element(By.XPATH, "//time")
            post_data["date"] = time_elem.get_attribute("datetime")
            # Extract hour from ISO 8601 datetime (e.g., "2025-08-09T12:34:56.000Z")
            post_data["post_hour"] = datetime.strptime(post_data["date"], "%Y-%m-%dT%H:%M:%S.%fZ").hour
            print(f"📅 Date: {post_data['date']} | Hour: {post_data['post_hour']}")
        except (NoSuchElementException, ValueError):
            post_data["date"] = ""
            post_data["post_hour"] = 0
            print("Could not get date")

        try:
            likes_elem = driver.find_element(
                By.XPATH,
                "//span[contains(text(), 'likes')] | //meta[@property='og:like_count'] | //div[contains(text(), 'likes')]/span"
            )
            raw_likes = likes_elem.text or likes_elem.get_attribute("content")
            post_data["raw_likes"] = raw_likes
            post_data["likes"] = normalize_likes(raw_likes)
            print(f"Updated likes: {raw_likes}")
        except NoSuchElementException:
            print("Could not get likes")


       # TODO: fix that classified outputs thing
        try:
            image_elem = driver.find_element(By.XPATH, "//div[contains(@class, '_aagv')]/img")
            image_src = image_elem.get_attribute("src")
            image_path = f"classified_outputs/post_{username}_{i+1}.jpg"
            r = requests.get(image_src, stream=True)
            if r.status_code == 200:
                with open(image_path, "wb") as f:
                    for chunk in r.iter_content(1024):
                        f.write(chunk)
                post_data["image_path"] = image_path
                print(f"📥 Image downloaded: {image_path}")

                # Image processing
                post_data["pose_keypoints"] = get_pose_keypoints(image_path)
                post_data["aesthetic_score"] = get_aesthetic_score(image_path)
                post_data["face_count"] = get_face_count(image_path)
                post_data["color_mean_rgb"], post_data["color_histogram"] = get_color_stats(image_path)
                print(f"Processed image features for {image_path}")
            else:
                print("Image download failed")
        except NoSuchElementException:
            post_data["image_path"] = ""
            print("Image not found")

        # Caption processing
        if post_data["caption"]:
            post_data["caption_length"], post_data["hashtag_count"], post_data["emoji_count"] = get_caption_stats(post_data["caption"])
            print(f"Processed caption: Length={post_data['caption_length']}, Hashtags={post_data['hashtag_count']}, Emojis={post_data['emoji_count']}")

        # Calculate like-to-follower ratio
        post_data["like_follower_ratio"] = (
            post_data["likes"] / follower_count if follower_count > 0 else 0
        )

        driver.close()
        driver.switch_to.window(driver.window_handles[0])
        time.sleep(random.uniform(1, 2))

    print(f"Collected {len(posts_data)} posts from {profile_url}")
    return posts_data

all_posts = []
print(f"\nStarting extraction for {len(profile_urls)} profiles …")
for profile_url in tqdm(profile_urls, desc="Processing profiles"):
    try:
        posts = scrape_posts_from_profile(profile_url)
        all_posts.extend(posts)
    except Exception as e:
        print(f"Error processing {profile_url}: {e}")
    time.sleep(random.uniform(4, 8))

df = pd.DataFrame(all_posts)
output_file = "instagram_following_posts.csv"
df.to_csv(output_file, index=False, encoding="utf-8")
print(f"\nDone! Saved {len(df)} rows to {output_file}")

pose_detector.close()
face_detector.close()
driver.quit()