def build_video_format_selector(selected_quality):
    """
    Seletor de formato multi-site.
    YouTube costuma ter bestvideo+bestaudio; Reddit/IG/TikTok/X muitas vezes só têm stream progressivo.
    """
    quality_map = {
        "4K (2160p)": "2160",
        "Full HD (1080p)": "1080",
        "HD (720p)": "720",
        "SD (480p)": "480",
    }
    if selected_quality in quality_map:
        height = quality_map[selected_quality]
        return (
            f"bestvideo[height<={height}]+bestaudio/"
            f"best[height<={height}]/"
            f"bv*[height<={height}]+ba/"
            f"b[height<={height}]/best"
        )
    return "bv*+ba/b"
