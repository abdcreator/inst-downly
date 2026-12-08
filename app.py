import io, os, re, tempfile, time
from flask import Flask, request, send_file, jsonify
import yt_dlp
import imageio_ffmpeg

app = Flask(__name__)
BASE = os.path.dirname(os.path.abspath(__file__))
REEL = re.compile(r"^(?:https?://)?(www\.)?instagram\.com/(?:(?!share/)[\w.]+/)?(reel|reels|p)/([\w-]+)")
hits = {}  # IP -> recent request times
stats = {"success": 0, "failed": 0}


@app.get("/google3b68e5efdec3efb6.html")
def google_verify():
    return "google-site-verification: google3b68e5efdec3efb6.html"


LOGO = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><rect width="64" height="64" rx="18" fill="#4b3df5"/><path d="M32 13v28M20 30l12 12 12-12M18 51h28" fill="none" stroke="#fff" stroke-width="6" stroke-linecap="round" stroke-linejoin="round"/></svg>'


@app.get("/favicon.svg")
@app.get("/favicon.ico")
def favicon():
    return LOGO, 200, {"Content-Type": "image/svg+xml"}


@app.get("/admin")
def admin():
    password = os.environ.get("ADMIN_PASSWORD")
    auth = request.authorization
    if not password or not auth or auth.password != password:
        return "Login required", 401, {"WWW-Authenticate": 'Basic realm="Admin"'}
    return f"Successful: {stats['success']} | Failed: {stats['failed']}"


@app.get("/")
def home():
    return send_file(os.path.join(BASE, "index.html"))


@app.post("/download")
def download():
    data = request.get_json(silent=True) or {}
    url = str(data.get("url", "")).strip()
    if re.match(r"^https://(www\.)?instagram\.com/share/", url):
        from curl_cffi import requests as curl
        try:
            url = curl.get(url, impersonate="chrome", timeout=15).url
        except Exception as e:
            app.logger.error(e)
    match = REEL.match(url)
    if not match:
        return jsonify(error="Please paste a valid Instagram reel link."), 400

    # limit: 5 downloads per minute per IP
    ip = request.headers.get("X-Forwarded-For", request.remote_addr or "").split(",")[-1].strip()
    now = time.time()
    recent = [t for t in hits.get(ip, []) if now - t < 60]
    if len(recent) >= 5:
        return jsonify(error="Too many requests. Please try again in 1 minute."), 429
    hits[ip] = recent + [now]

    code = match.group(3)
    with tempfile.TemporaryDirectory() as folder:
        options = {
            "outtmpl": os.path.join(folder, "video.%(ext)s"),
            "format": "bv*[ext=mp4]+ba[ext=m4a]/bv*+ba/b",
            "format_sort": ["vcodec:h264"],
            "merge_output_format": "mp4",
            "ffmpeg_location": imageio_ffmpeg.get_ffmpeg_exe(),
            "noplaylist": True,
            "quiet": True,
            "max_filesize": 80 * 1024 * 1024,
        }
        try:
            with yt_dlp.YoutubeDL(options) as ydl:
                ydl.download([f"https://www.instagram.com/reel/{code}/"])
            path = os.path.join(folder, os.listdir(folder)[0])
            with open(path, "rb") as f:
                video = io.BytesIO(f.read())
        except Exception as e:
            app.logger.error(e)
            stats["failed"] += 1
            return jsonify(error="Download failed. The reel may be private, or Instagram blocked the request."), 502

    stats["success"] += 1
    return send_file(video, mimetype="video/mp4", as_attachment=True,
                     download_name=f"reel-{code}.mp4")


if __name__ == "__main__":
    app.run(debug=True)
