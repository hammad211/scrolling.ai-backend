import cv2
import textwrap
import requests
import subprocess
import os

def add_multiline_text_to_video(input_path, output_path, hook,font_scale=1, color=(255, 255, 255), line_spacing=10):
    print(f"Adding text to video: {input_path}")
    text = '\n'.join(textwrap.wrap(hook, width=37, break_long_words=False, break_on_hyphens=False))

    cap = cv2.VideoCapture(input_path)
    fourcc = cv2.VideoWriter_fourcc(*'mp4v')
    fps = cap.get(cv2.CAP_PROP_FPS)
    w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))

    out = cv2.VideoWriter(output_path, fourcc, fps, (w, h))

    lines = text.split('\n')
    font = cv2.FONT_HERSHEY_SIMPLEX
    thickness = 2

    total_text_height = sum(cv2.getTextSize(line, font, font_scale, thickness)[0][1] + line_spacing for line in lines)
    y0 = (h - total_text_height) // 2

    while cap.isOpened():
        ret, frame = cap.read()
        if not ret:
            break

        y = y0
        for line in lines:
            text_size, _ = cv2.getTextSize(line, font, font_scale, thickness)
            text_width, text_height = text_size
            x = (w - text_width) // 2

            # Outline
            for dx in [-1, 0, 1]:
                for dy in [-1, 0, 1]:
                    if dx != 0 or dy != 0:
                        cv2.putText(frame, line, (x + dx, y + dy + text_height), font, font_scale, (0, 0, 0), thickness + 2)

            # Main text
            cv2.putText(frame, line, (x, y + text_height), font, font_scale, color, thickness)
            y += text_height + line_spacing

        out.write(frame)

    cap.release()
    out.release()
    print(f"Text added. Saved to: {output_path}")
    
def download_video(url, output_path):
    print(f"Downloading video from: {url}")
    response = requests.get(url, stream=True)
    with open(output_path, 'wb') as f:
        for chunk in response.iter_content(chunk_size=8192):
            f.write(chunk)
    print(f"Downloaded to: {output_path}")

def encode_video(input_path, output_path):
    print(f"Encoding {input_path} to {output_path}")
    subprocess.run([
        "ffmpeg", "-y",
        "-i", input_path,
        "-vf", "scale=1280:720",
        "-r", "30",
        "-c:v", "libx264",
        "-preset", "fast",
        "-crf", "23",
        "-c:a", "aac",
        "-movflags", "+faststart",
        output_path
    ], check=True)
    print(f"Encoded: {output_path}")


def create_concat_file(video_paths, file_path):
    with open(file_path, "w") as f:
        for path in video_paths:
            f.write(f"file '{os.path.abspath(path)}'\n")


def concatenate_videos(concat_file_path, output_path):
    print("Concatenating videos...")
    subprocess.run([
        "ffmpeg", "-y",
        "-f", "concat",
        "-safe", "0",
        "-i", concat_file_path,
        "-c", "copy",
        output_path
    ], check=True)
    print(f"Final video saved to: {output_path}")

def remove_folders_and_files(user_folder):
    # List of file paths to remove
    file_paths = [
        f"{user_folder}/avatar_raw.mp4",
        f"{user_folder}/avatar_with_text.mp4",
        f"{user_folder}/demo.mp4",
        f"{user_folder}/encoded_avatar.mp4",
        f"{user_folder}/encoded_demo.mp4",
        f"{user_folder}/concat_list.txt",
        f"{user_folder}/final_output.mp4"
    ]

    # Remove files if they exist
    for path in file_paths:
        if os.path.exists(path):
            try:
                os.remove(path)
            except Exception as e:
                print(f"Error removing {path}: {e}")

    # Optionally remove the folder if it's empty
    if os.path.isdir(user_folder) and not os.listdir(user_folder):
        try:
            os.rmdir(user_folder)  # Only removes empty folder
        except Exception as e:
            print(f"Error removing directory {user_folder}: {e}")