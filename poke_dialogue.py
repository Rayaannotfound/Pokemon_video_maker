

from __future__ import annotations

import io
import os
import tempfile
from typing import List, Tuple

from flask import Flask, request, render_template_string, send_file, redirect, url_for, flash
from werkzeug.utils import secure_filename

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from moviepy import VideoClip, AudioFileClip, CompositeAudioClip  # <-- for the video editing



DEFAULT_FONT_PATH = None  # Its in the directory
MAX_TEXT_BOXES = 40

# --- SFX config (ADDED) ---
A_BUTTON_SFX_PATH = "a_button_1.mp3"  # TODO: MAke work with the video
A_BUTTON_SFX_VOL = 0.9

app = Flask(__name__)
app.secret_key = os.environ.get("FLASK_SECRET_KEY", "dev-secret")


def parse_rgb(s: str) -> Tuple[int, int, int]:
    parts = [int(p.strip()) for p in s.split(",")]
    if len(parts) != 3:
        raise ValueError("RGB must be 'r,g,b'")
    return tuple(parts)  

# so it stays in the box like it should
def wrap_text(text: str, font: ImageFont.FreeTypeFont, max_width: int, draw: ImageDraw.ImageDraw) -> List[str]:
    words = text.split()
    lines: List[str] = []
    current = ""
    for w in words:
        test = (current + " " + w).strip()
        if draw.textlength(test, font=font) <= max_width:
            current = test
        else:
            if current:
                lines.append(current)
            current = w
    if current:
        lines.append(current)
    return lines

# For that retro Pokemon look
def letter_count_up_to_time(t: float, chars_per_sec: float, total_chars: int) -> int:
    k = int(t * chars_per_sec)
    return max(0, min(total_chars, k))

# Visuals that look like Pokemon
def build_clip(
    texts: List[str],
    font_path: str,
    width: int = 1080,
    height: int = 1920,
    fps: int = 30,
    bg_color: Tuple[int, int, int] = (24, 28, 52),
    box_color: Tuple[int, int, int] = (214, 219, 220),
    box_outline: Tuple[int, int, int] = (52, 58, 64),
    text_color: Tuple[int, int, int] = (16, 24, 32),
    font_size: int = 44,
    chars_per_sec: float = 22.0,
    hold_end: float = 1.0,
):
    W, H = width, height

    # Pre-layout
    font = ImageFont.truetype(font_path, font_size)
    dummy = Image.new("RGB", (W, H))
    ddraw = ImageDraw.Draw(dummy)

    margin = int(0.06 * W)
    box_h = int(0.28 * H)
    box_y0 = H - box_h - margin
    box_y1 = H - margin
    box_x0 = margin
    box_x1 = W - margin

    text_margin = int(0.045 * W)
    text_max_w = (box_x1 - box_x0) - 2 * text_margin

    wrapped_lines_per_box = []
    total_chars_per_box = []
    for t in texts:
        lines = wrap_text(t, font, text_max_w, ddraw)
        wrapped_lines_per_box.append(lines)
        total_chars_per_box.append(sum(len(line) for line in lines) + max(0, len(lines) - 1))
    # Ensures a typewriting like feel to it.
    secs_per_char = 1.0 / max(1e-6, chars_per_sec)
    box_durations = [max(1.0, c * secs_per_char + 0.6) for c in total_chars_per_box]
    total_duration = sum(box_durations) + hold_end

    # The box that holds the dialogue
    def draw_box_bg() -> Image.Image:
        img = Image.new("RGB", (W, H), bg_color)
        draw = ImageDraw.Draw(img)
        draw.rounded_rectangle((box_x0, box_y0, box_x1, box_y1), 24, fill=box_color)
        draw.rounded_rectangle((box_x0, box_y0, box_x1, box_y1), 24, outline=box_outline, width=5)
        return img

    base_bg = draw_box_bg()

    def make_frame(t: float):
        # Which dialogue box?
        time_acc = 0.0
        for i, dur in enumerate(box_durations):
            if t < time_acc + dur:
                box_idx = i
                t_in_box = t - time_acc
                break
            time_acc += dur
        else:
            # After all text: hold last fully
            img = base_bg.copy()
            draw = ImageDraw.Draw(img)
            lines = wrapped_lines_per_box[-1]
            y = box_y0 + text_margin
            for line in lines:
                draw.text((box_x0 + text_margin, y), line, font=font, fill=text_color)
                y += font_size + int(font_size * 0.4)
            return np.array(img)

        lines = wrapped_lines_per_box[box_idx]
        full_text = "\n".join(lines)
        total_chars = len(full_text)
        reveal = letter_count_up_to_time(t_in_box, chars_per_sec, total_chars)

        img = base_bg.copy()
        draw = ImageDraw.Draw(img)
        revealed_text = full_text[:reveal]
        revealed_lines = revealed_text.split("\n") if revealed_text else [""]
        y = box_y0 + text_margin
        for line in revealed_lines:
            draw.text((box_x0 + text_margin, y), line, font=font, fill=text_color)
            y += font_size + int(font_size * 0.4)
        return np.array(img)

    clip = VideoClip(make_frame, duration=total_duration).with_fps(fps)
    try:
        if os.path.exists(A_BUTTON_SFX_PATH):
            sfx = AudioFileClip(A_BUTTON_SFX_PATH).volumex(A_BUTTON_SFX_VOL)

            
            cue_times = []
            acc = 0.0
            for dur in box_durations:
                acc += dur
                cue_times.append(acc)  

            audio_clips = [sfx.with_start(t) for t in cue_times]
            composite = CompositeAudioClip(audio_clips).with_duration(total_duration + sfx.duration)
            clip = clip.with_audio(composite)
        else:
            pass
    except Exception as _e:
        pass
  

    return clip



# Yes yes I know, this looks messy but it works and I wanted to be...experimental
INDEX_HTML = """
<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>Poké-Style Text Generator</title>
    <style>
      body{font-family:system-ui, -apple-system, Segoe UI, Roboto, Arial; background:#10131a; color:#e6e9ef; margin:0;}
      .wrap{max-width:900px; margin:40px auto; padding:24px;}
      .card{background:#1a1f2b; border-radius:16px; padding:20px; box-shadow:0 10px 30px rgba(0,0,0,.25)}
      label{display:block; margin:10px 0 6px; font-size:14px; color:#cbd5e1}
      input, select, textarea{width:100%; padding:10px 12px; border-radius:8px; border:1px solid #2a3142; background:#0f1420; color:#e6e9ef}
      .row{display:grid; grid-template-columns:1fr 1fr; gap:12px}
      .row3{display:grid; grid-template-columns:1fr 1fr 1fr; gap:12px}
      .btn{display:inline-block; background:#4c8bf5; border:none; color:white; padding:12px 16px; border-radius:10px; cursor:pointer; font-weight:600; margin-top:14px}
      .btn:disabled{opacity:.6; cursor:not-allowed}
      .muted{color:#94a3b8; font-size:13px}
      .text-item{background:#121829; border:1px dashed #2a3142; border-radius:10px; padding:10px 12px; margin-top:10px}
    </style>
  </head>
  <body>
    <div class="wrap">
      <div class="card">
        <h2>Poké-Style Text Generator</h2>
        <p class="muted">Create an Instagram-ready vertical MP4 with a retro dialogue box + typewriter effect. No sprites in this version — add them later in your editor.</p>
        {% with messages = get_flashed_messages() %}
          {% if messages %}
            <ul>
              {% for msg in messages %}<li>{{ msg }}</li>{% endfor %}
            </ul>
          {% endif %}
        {% endwith %}
        <form action="{{ url_for('generate') }}" method="post" enctype="multipart/form-data" id="genForm">
          <label>How many dialogue boxes?</label>
          <input type="number" min="1" max="{{ max_boxes }}" value="3" id="count" name="count" required>

          <div id="texts"></div>

          <div class="row">
            <div>
              <label>Upload TTF font (recommended)</label>
              <input type="file" name="font_file" accept=".ttf,.otf">
              <div class="muted">Or leave empty to use server default (if configured).</div>
            </div>
            <div>
              <label>Font size</label>
              <input type="number" name="font_size" value="44" min="18" max="96">
            </div>
          </div>

          <div class="row3" style="margin-top:10px">
            <div>
              <label>Chars per second</label>
              <input type="number" name="cps" value="22" min="5" max="80">
            </div>
            <div>
              <label>Hold end (sec)</label>
              <input type="number" name="hold_end" value="1.2" min="0" step="0.1">
            </div>
            <div>
              <label>FPS</label>
              <input type="number" name="fps" value="30" min="12" max="60">
            </div>
          </div>

          <div class="row3" style="margin-top:10px">
            <div>
              <label>Background RGB</label>
              <input type="text" name="bg" value="24,28,52">
            </div>
            <div>
              <label>Box RGB</label>
              <input type="text" name="box" value="214,219,220">
            </div>
            <div>
              <label>Outline RGB</label>
              <input type="text" name="outline" value="52,58,64">
            </div>
          </div>

          <div class="row" style="margin-top:10px">
            <div>
              <label>Text RGB</label>
              <input type="text" name="text_rgb" value="16,24,32">
            </div>
            <div>
              <label>Canvas size (WxH)</label>
              <input type="text" name="size" value="1080x1920">
            </div>
          </div>

          <button class="btn" type="submit">Generate video</button>
        </form>
      </div>
    </div>

    <script>
      const countEl = document.getElementById('count');
      const textsEl = document.getElementById('texts');
      function renderInputs(){
        const n = Math.max(1, Math.min({{ max_boxes }}, parseInt(countEl.value||'1')));
        textsEl.innerHTML = '';
        for(let i=0;i<n;i++){
          const div = document.createElement('div');
          div.className = 'text-item';
          div.innerHTML = `
            <label>Text ${i+1}</label>
            <textarea name="text_${i}" rows="2" placeholder="Enter dialogue line ${i+1}" required></textarea>
          `;
          textsEl.appendChild(div);
        }
      }
      countEl.addEventListener('input', renderInputs);
      renderInputs();
    </script>
  </body>
</html>
"""

# I'm what some would call "experimental" so I decided to render the html in the python script, as string :)
@app.get("/")
def index():
    return render_template_string(INDEX_HTML, max_boxes=MAX_TEXT_BOXES)


@app.post("/generate")
def generate():
    # Parse inputs
    try:
        count = int(request.form.get("count", "1"))
        count = max(1, min(MAX_TEXT_BOXES, count))
        texts = []
        for i in range(count):
            t = (request.form.get(f"text_{i}") or "").strip()
            if not t:
                t = "..."
            texts.append(t)

        # Font handling
        font_file = request.files.get("font_file")
        tmp_font_path = None
        if font_file and font_file.filename:
            filename = secure_filename(font_file.filename)
            _, ext = os.path.splitext(filename)
            if ext.lower() not in {".ttf", ".otf"}:
                flash("Please upload a .ttf or .otf font file.")
                return redirect(url_for('index'))
            tmp_font_fd, tmp_font_path = tempfile.mkstemp(suffix=ext)
            os.close(tmp_font_fd)
            font_file.save(tmp_font_path)
            font_path = tmp_font_path
        elif DEFAULT_FONT_PATH and os.path.exists(DEFAULT_FONT_PATH):
            font_path = DEFAULT_FONT_PATH
        else:
            flash("No font provided. Try again")
            return redirect(url_for('index'))
        # Had to keep testing this till it was perfect
        font_size = int(request.form.get("font_size", 44))
        cps = float(request.form.get("cps", 22))
        hold_end = float(request.form.get("hold_end", 1.2))
        fps = int(request.form.get("fps", 30))
        bg = parse_rgb(request.form.get("bg", "24,28,52"))
        box = parse_rgb(request.form.get("box", "214,219,220"))
        outline = parse_rgb(request.form.get("outline", "52,58,64"))
        text_rgb = parse_rgb(request.form.get("text_rgb", "16,24,32"))
        size_str = request.form.get("size", "1080x1920").lower().replace(" ", "")
        if "x" not in size_str:
            raise ValueError("Canvas size must be like 1080x1920")
        W, H = [int(p) for p in size_str.split("x", 1)]

        clip = build_clip(
            texts=texts,
            font_path=font_path,
            width=W,
            height=H,
            fps=fps,
            bg_color=bg,
            box_color=box,
            box_outline=outline,
            text_color=text_rgb,
            font_size=font_size,
            chars_per_sec=cps,
            hold_end=hold_end,
        )

        # The video gets made here
        tmp_fd, tmp_path = tempfile.mkstemp(suffix=".mp4")
        os.close(tmp_fd)
        clip.write_videofile(
            tmp_path,
            fps=fps,
            codec="libx264",
            audio=True,          
            preset="medium",
            bitrate="5000k",
            threads=4,
            logger=None,
        )
        clip.close()

        with open(tmp_path, "rb") as f:
            data = f.read()
        os.remove(tmp_path)
        if tmp_font_path and os.path.exists(tmp_font_path):
            os.remove(tmp_font_path)

        return send_file(
            io.BytesIO(data),
            as_attachment=True,
            download_name="oak_dialogue.mp4",
            mimetype="video/mp4",
        )

    except Exception as e:
        flash(f"Error: {e}")
        return redirect(url_for('index'))


if __name__ == "__main__":
    app.run(debug=True, host="127.0.0.1", port=9000)
