import cv2
import textwrap
import requests
import subprocess
import os
import shutil
from PIL import ImageFont, ImageDraw, Image
import numpy as np

# def add_multiline_text_to_video(input_path, output_path, hook, alignment, font_scale=1, color=(255, 255, 255), line_spacing=10):
#     print(f"Adding text to video: {input_path}")
#     text = '\n'.join(textwrap.wrap(hook, width=37, break_long_words=False, break_on_hyphens=False))

#     cap = cv2.VideoCapture(input_path)
#     fourcc = cv2.VideoWriter_fourcc(*'mp4v')
#     fps = cap.get(cv2.CAP_PROP_FPS)
#     w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
#     h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))

#     out = cv2.VideoWriter(output_path, fourcc, fps, (w, h))

#     lines = text.split('\n')
#     font = cv2.FONT_HERSHEY_SIMPLEX
#     thickness = 2

#     total_text_height = sum(cv2.getTextSize(line, font, font_scale, thickness)[0][1] + line_spacing for line in lines) - line_spacing

#     margin = 100

#     if alignment == 'top':
#         y0 = margin
#     elif alignment == 'bottom':
#         y0 = h - total_text_height - margin
#     else:  # middle or default
#         y0 = (h - total_text_height) // 2

#     while cap.isOpened():
#         ret, frame = cap.read()
#         if not ret:
#             break

#         y = y0
#         for line in lines:
#             text_size, _ = cv2.getTextSize(line, font, font_scale, thickness)
#             text_width, text_height = text_size
#             x = (w - text_width) // 2

#             # Outline
#             for dx in [-1, 0, 1]:
#                 for dy in [-1, 0, 1]:
#                     if dx != 0 or dy != 0:
#                         cv2.putText(frame, line, (x + dx, y + dy + text_height), font, font_scale, (0, 0, 0), thickness + 2)

#             # Main text
#             cv2.putText(frame, line, (x, y + text_height), font, font_scale, color, thickness)
#             y += text_height + line_spacing

#         out.write(frame)

#     cap.release()
#     out.release()
#     print(f"Text added. Saved to: {output_path}")
    
def add_text_with_custom_font(frame, lines, font_path, font_size, alignment, color=(255, 255, 255), line_spacing=10):
    img_pil = Image.fromarray(frame)
    draw = ImageDraw.Draw(img_pil)

    font = ImageFont.truetype(font_path, font_size)
    w, h = img_pil.size

    line_heights = [draw.textbbox((0, 0), line, font=font)[3] for line in lines]
    total_text_height = sum(line_heights) + (len(lines) - 1) * line_spacing

    margin = 100
    if alignment == 'top':
        y = margin
    elif alignment == 'bottom':
        y = h - total_text_height - margin
    else:
        y = (h - total_text_height) // 2

    for i, line in enumerate(lines):
        text_width = draw.textbbox((0, 0), line, font=font)[2]
        x = (w - text_width) // 2

        # Slim black shadow (outline)
        shadow_offset = 1
        # Draw outline in all 8 directions around the text
        for dx in range(-shadow_offset, shadow_offset + 1):
            for dy in range(-shadow_offset, shadow_offset + 1):
                if dx != 0 or dy != 0:
                    draw.text((x + dx, y + dy), line, font=font, fill=(0, 0, 0))


        # Main white text
        draw.text((x, y), line, font=font, fill=color)
        y += line_heights[i] + line_spacing

    return np.array(img_pil)

def add_multiline_text_to_video(input_path, output_path, hook, alignment='top', font_size=36):
    print(f"Adding text to video: {input_path}")
    base_dir = os.path.dirname(os.path.abspath(__file__))
    font_path = os.path.join(base_dir, 'TikTokDisplayMedium.ttf')
    cap = cv2.VideoCapture(input_path)
    fourcc = cv2.VideoWriter_fourcc(*'mp4v')
    fps = cap.get(cv2.CAP_PROP_FPS)
    w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    out = cv2.VideoWriter(output_path, fourcc, fps, (w, h))

    text = '\n'.join(textwrap.wrap(hook, width=30, break_long_words=False, break_on_hyphens=False))
    lines = text.split('\n')

    while cap.isOpened():
        ret, frame = cap.read()
        if not ret:
            break

        frame = add_text_with_custom_font(frame, lines, font_path, font_size, alignment)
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

def encode_video(input_path, output_path, aspect_ratio="9:16"):
    """
    Encode video with specified aspect ratio.
    
    Args:
        input_path (str): Path to input video file
        output_path (str): Path to output encoded video file
        aspect_ratio (str): Aspect ratio - "16:9" for landscape, "9:16" for portrait
    """
    print(f"Encoding {input_path} to {output_path} with aspect ratio {aspect_ratio}")
    
    # Check if input file exists and has content
    if not os.path.exists(input_path):
        print(f"ERROR: Input file {input_path} does not exist!")
        return False
    
    input_size = os.path.getsize(input_path)
    print(f"Input file size: {input_size} bytes")
    
    if input_size == 0:
        print(f"ERROR: Input file {input_path} is empty!")
        return False
    
    # Set scale filter based on aspect ratio
    if aspect_ratio == "9:16":
        scale_filter = "scale= 576:1024"  # Portrait for mobile/TikTok
    else:
        scale_filter = "scale= 1024:576"  # Default landscape for backward compatibility
    
    try:
        result = subprocess.run([
            "ffmpeg", "-y",
            "-i", input_path,
            "-vf", scale_filter,
            "-r", "30",
            "-c:v", "libx264",
            "-preset", "fast",
            "-crf", "23",
            "-c:a", "aac",
            "-movflags", "+faststart",
            output_path
        ], check=True, capture_output=True, text=True)
        
        # Check if output file was created and has content
        if os.path.exists(output_path):
            output_size = os.path.getsize(output_path)
            print(f"Output file size: {output_size} bytes")
            
            if output_size == 0:
                print(f"ERROR: Output file {output_path} is empty!")
                print(f"FFmpeg stderr: {result.stderr}")
                return False
            else:
                print(f"Encoded: {output_path} ({aspect_ratio}) - {output_size} bytes")
                return True
        else:
            print(f"ERROR: Output file {output_path} was not created!")
            print(f"FFmpeg stderr: {result.stderr}")
            return False
            
    except subprocess.CalledProcessError as e:
        print(f"ERROR: FFmpeg failed with return code {e.returncode}")
        print(f"FFmpeg stderr: {e.stderr}")
        return False
    except Exception as e:
        print(f"ERROR: Unexpected error during encoding: {e}")
        return False


def create_concat_file(video_paths, file_path):
    with open(file_path, "w") as f:
        for path in video_paths:
            f.write(f"file '{os.path.abspath(path)}'\n")


def concatenate_videos(concat_file_path, output_path, max_size_mb=50):
    print("Concatenating videos...")
    
    # Check if concat file exists
    if not os.path.exists(concat_file_path):
        print(f"ERROR: Concat file {concat_file_path} does not exist!")
        return False
    
    # Check if all input videos exist
    with open(concat_file_path, 'r') as f:
        video_paths = [line.strip().replace("file '", "").replace("'", "") for line in f if line.strip().startswith("file '")]
    
    print(f"Found {len(video_paths)} videos to concatenate:")
    for i, path in enumerate(video_paths):
        if os.path.exists(path):
            size = os.path.getsize(path)
            print(f"  {i+1}. {path} - {size} bytes")
        else:
            print(f"  {i+1}. {path} - FILE NOT FOUND!")
            return False
    
    # Create temporary output path for initial concatenation
    temp_output_path = output_path.replace('.mp4', '_temp.mp4')
    
    try:
        result = subprocess.run([
            "ffmpeg", "-y",
            "-f", "concat",
            "-safe", "0",
            "-i", concat_file_path,
            "-c", "copy",
            temp_output_path
        ], check=True, capture_output=True, text=True)
        
        # Check if output file was created and has content
        if not os.path.exists(temp_output_path) or os.path.getsize(temp_output_path) == 0:
            print(f"ERROR: Concatenated video {temp_output_path} is empty or missing!")
            print(f"FFmpeg stderr: {result.stderr}")
            return False
        
        temp_size = os.path.getsize(temp_output_path)
        print(f"Concatenated video size: {temp_size} bytes")
        
        # Apply compression if needed
        if not compress_video_if_large(temp_output_path, output_path, max_size_mb):
            print(f"WARNING: Failed to compress concatenated video, using uncompressed version")
            # If compression fails, use the uncompressed version
            try:
                shutil.copy2(temp_output_path, output_path)
                print(f"Using uncompressed video: {output_path}")
            except Exception as e:
                print(f"ERROR: Failed to copy uncompressed video: {e}")
                return False
        
        # Clean up temporary file
        if os.path.exists(temp_output_path):
            os.remove(temp_output_path)
        
        # Final validation
        if os.path.exists(output_path):
            final_size = os.path.getsize(output_path)
            print(f"Final video saved to: {output_path} - {final_size} bytes")
            return True
        else:
            print(f"ERROR: Final video {output_path} was not created!")
            return False
            
    except subprocess.CalledProcessError as e:
        print(f"ERROR: FFmpeg failed with return code {e.returncode}")
        print(f"FFmpeg stderr: {e.stderr}")
        return False
    except Exception as e:
        print(f"ERROR: Unexpected error during concatenation: {e}")
        return False

def compress_video_if_large(input_path, output_path, max_size_mb=50):
    """
    Compress video if it's larger than the specified size while maintaining quality.
    
    Args:
        input_path (str): Path to input video file
        output_path (str): Path to output compressed video file
        max_size_mb (int): Maximum file size in MB before compression is applied
        
    Returns:
        bool: True if compression was successful or not needed, False otherwise
    """
    if not os.path.exists(input_path):
        print(f"ERROR: Input file {input_path} does not exist!")
        return False
    
    input_size = os.path.getsize(input_path)
    input_size_mb = input_size / (1024 * 1024)
    max_size_bytes = max_size_mb * 1024 * 1024
    
    print(f"Input video size: {input_size_mb:.2f} MB")
    
    # If file is already small enough, just copy it
    if input_size <= max_size_bytes:
        print(f"Video size ({input_size_mb:.2f} MB) is within acceptable range, no compression needed")
        try:
            shutil.copy2(input_path, output_path)
            return True
        except Exception as e:
            print(f"ERROR: Failed to copy video: {e}")
            return False
    
    print(f"Video size ({input_size_mb:.2f} MB) exceeds {max_size_mb} MB, applying compression...")
    
    # Try multiple compression strategies with increasing aggressiveness
    compression_strategies = [
        # Strategy 1: High quality compression
        {
            "preset": "slow",
            "crf": "20",
            "audio_bitrate": "128k"
        },
        # Strategy 2: Medium quality compression
        {
            "preset": "medium", 
            "crf": "23",
            "audio_bitrate": "96k"
        },
        # Strategy 3: More aggressive compression
        {
            "preset": "fast",
            "crf": "26", 
            "audio_bitrate": "64k"
        }
    ]
    
    for i, strategy in enumerate(compression_strategies, 1):
        print(f"Trying compression strategy {i}: preset={strategy['preset']}, crf={strategy['crf']}")
        
        try:
            result = subprocess.run([
                "ffmpeg", "-y",
                "-i", input_path,
                "-c:v", "libx264",
                "-preset", strategy["preset"],
                "-crf", strategy["crf"],
                "-c:a", "aac",
                "-b:a", strategy["audio_bitrate"],
                "-movflags", "+faststart",
                output_path
            ], check=True, capture_output=True, text=True)
            
            # Check if output file was created and has content
            if os.path.exists(output_path):
                output_size = os.path.getsize(output_path)
                output_size_mb = output_size / (1024 * 1024)
                compression_ratio = (1 - output_size / input_size) * 100
                
                print(f"Compressed video size: {output_size_mb:.2f} MB")
                print(f"Compression ratio: {compression_ratio:.1f}%")
                
                if output_size == 0:
                    print(f"ERROR: Compressed video {output_path} is empty!")
                    continue
                elif output_size > max_size_bytes * 1.5:  # If still too large, try next strategy
                    print(f"Video still too large ({output_size_mb:.2f} MB), trying next strategy...")
                    continue
                else:
                    print(f"✅ Video compressed successfully with strategy {i}: {output_path} ({output_size_mb:.2f} MB)")
                    return True
            else:
                print(f"ERROR: Compressed video {output_path} was not created!")
                continue
                
        except subprocess.CalledProcessError as e:
            print(f"ERROR: FFmpeg compression strategy {i} failed with return code {e.returncode}")
            print(f"FFmpeg stderr: {e.stderr}")
            continue
        except Exception as e:
            print(f"ERROR: Unexpected error during compression strategy {i}: {e}")
            continue
    
    # If all strategies failed, try a simple copy as fallback
    print("All compression strategies failed, using original video as fallback")
    try:
        shutil.copy2(input_path, output_path)
        print(f"Fallback: Copied original video to {output_path}")
        return True
    except Exception as e:
        print(f"ERROR: Fallback copy also failed: {e}")
        return False


def remove_folders_and_files(user_folder):
    if os.path.exists(user_folder):
        try:
            shutil.rmtree(user_folder)
        except Exception as e:
            print(f"Error removing folder {user_folder}: {e}")

def get_video_duration(video_path):
    """
    Get video duration in seconds using ffprobe.
    
    Args:
        video_path (str): Path to video file
        
    Returns:
        int: Duration in seconds, or 0 if error
    """
    try:
        result = subprocess.run([
            "ffprobe", "-v", "quiet", "-show_entries", "format=duration", 
            "-of", "csv=p=0", video_path
        ], capture_output=True, text=True, check=True)
        
        duration = float(result.stdout.strip())
        return int(duration)
    except (subprocess.CalledProcessError, ValueError, FileNotFoundError) as e:
        print(f"Error getting video duration for {video_path}: {e}")
        return 0

def get_audio_duration(file_path):
    """
    Extract audio duration using ffprobe
    Returns duration in seconds as float
    """
    try:
        # Use ffprobe to get duration
        cmd = [
            'ffprobe', 
            '-v', 'quiet', 
            '-show_entries', 'format=duration', 
            '-of', 'csv=p=0', 
            file_path
        ]
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
        
        if result.returncode == 0 and result.stdout.strip():
            duration = float(result.stdout.strip())
            return duration
        else:
            print(f"ffprobe error: {result.stderr}")
            return None
    except subprocess.TimeoutExpired:
        print("ffprobe timeout")
        return None
    except Exception as e:
        print(f"Error getting audio duration: {str(e)}")
        return None

def add_audio_to_video(video_path, audio_path, output_path):
    """
    Add audio to video using ffmpeg
    The audio will be looped/extended to match the video duration
    """
    try:
        # Get video duration
        video_duration = get_video_duration(video_path)
        if not video_duration:
            print("Could not get video duration, proceeding without audio")
            return False
        
        # Get audio duration
        audio_duration = get_audio_duration(audio_path)
        if not audio_duration:
            print("Could not get audio duration, proceeding without audio")
            return False
        
        # Create ffmpeg command to add audio to video
        # -stream_loop -1: loop the audio infinitely
        # -shortest: stop when video ends
        # -map 0:v:0: map video from first input
        # -map 1:a:0: map audio from second input
        cmd = [
            'ffmpeg',
            '-i', video_path,
            '-i', audio_path,
            '-c:v', 'copy',  # Copy video stream without re-encoding
            '-c:a', 'aac',   # Encode audio to AAC
            '-b:a', '128k',  # Audio bitrate
            '-shortest',     # Stop when shortest input ends
            '-y',            # Overwrite output file
            output_path
        ]
        
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        
        if result.returncode == 0:
            print(f"Successfully added audio to video: {output_path}")
            return True
        else:
            print(f"ffmpeg error: {result.stderr}")
            return False
            
    except subprocess.TimeoutExpired:
        print("ffmpeg timeout")
        return False
    except Exception as e:
        print(f"Error adding audio to video: {str(e)}")
        return False