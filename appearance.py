"""Colour palettes and operating system appearance detection."""

import subprocess
import sys


THEMES = {
    "light": {
        "header": "#E8F2FC", "panel": "#F4F9FF", "panel_opacity": 0.86, "harbor_tint": 0.03,
        "chrome": "#E8F2FC", "border": "#BDD7F2", "surface": "#EAF3FC",
        "field": "#FFFFFF", "field_border": "#9EC2E6", "field_hover": "#ECF5FE",
        "text": "#0F2942", "muted": "#4D6E91", "value": "#135A8F", "date": "#825113",
        "footer_bg": "#F4F9FF", "footer_text": "#1E3A5F", "subtitle": "#315477", "switch_border": "#739CC4",
        "rarity_rainbow": "#873D83", "rarity_gold": "#8C551C",
        "positive": "#166448", "on_time": "#0D5B51", "negative": "#A74032",
        "accent": "#1D6FD8", "accent_hover": "#1558B0", "accent_pressed": "#12498F",
        "accent_border": "#165DAF", "on_accent": "#FFFFFF", "marker": "#1D6FD8",
        "tab": "#DCEBFA", "tab_text": "#35587A", "heading": "#E0EEFB", "heading_hover": "#D3E6F8",
        "menu_border": "#9EC2E6", "menu_selected": "#DCEBFA", "menu_hover": "#E6F2FC",
        "scroll_track": "#E6F1FC", "scroll_thumb": "#79A5D0", "scroll_hover": "#4F82B6",
    },
    "dark": {
        "header": "#0F223A", "panel": "#132742", "panel_opacity": 0.82, "harbor_tint": 0.06,
        "chrome": "#10243C", "border": "#2D5480", "surface": "#1A324F",
        "field": "#193354", "field_border": "#366396", "field_hover": "#204066",
        "text": "#F0F6FC", "muted": "#8FB0D1", "value": "#8CE0F3", "date": "#F6C784",
        "footer_bg": "#10243C", "footer_text": "#8FB0D1", "subtitle": "#8FB0D1", "switch_border": "#366396",
        "rarity_rainbow": "#F3B8E5", "rarity_gold": "#F6C784",
        "positive": "#87E3B6", "on_time": "#87E3B6", "negative": "#FFAB96",
        "accent": "#2574C7", "accent_hover": "#3488E0", "accent_pressed": "#1D5FA4",
        "accent_border": "#4E91D4", "on_accent": "#FFFFFF", "marker": "#38BDF8",
        "tab": "#1A3557", "tab_text": "#8FB0D1", "heading": "#1E3B5E", "heading_hover": "#274973",
        "menu_border": "#366396", "menu_selected": "#214670", "menu_hover": "#284F76",
        "scroll_track": "#142C49", "scroll_thumb": "#366396", "scroll_hover": "#4A80B5",
    },
}


def get_system_theme():
    if sys.platform == "win32":
        import winreg

        try:
            path = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
                light, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
        except OSError:
            return "light"
        return "dark" if light == 0 else "light"
    if sys.platform == "darwin":
        try:
            result = subprocess.run(["defaults", "read", "-g", "AppleInterfaceStyle"],
                                    capture_output=True, text=True, timeout=1)
        except (OSError, subprocess.TimeoutExpired):
            return "light"
        return "dark" if result.returncode == 0 and result.stdout.strip() == "Dark" else "light"
    return "light"
