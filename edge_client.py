"""Gọi từ một worker trên Pi trung tâm. Không ghi dữ liệu vào giỏ."""
import json
import http.client
from urllib.request import urlopen


def read_stable():
    try:
        with urlopen("http://127.0.0.1:8011/weight", timeout=0.35) as res:
            data = json.load(res)
        if data["stable"] is True and data["simulated"] is False:
            return data["ts_ms"], data["grams"]
    except (OSError, http.client.HTTPException, ValueError, KeyError, TypeError):
        pass
    return None


if __name__ == "__main__":
    print(read_stable())
