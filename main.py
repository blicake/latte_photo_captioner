import base64
import csv
import os
from pathlib import Path
from tkinter import Tk
from tkinter.filedialog import askdirectory

import requests
from dotenv import load_dotenv


load_dotenv()

OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY")
OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"

# Vision model for image understanding.
# If needed, replace with another OpenRouter vision model.
MODEL = "qwen/qwen2.5-vl-72b-instruct"

ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}

PROMPT = """
Ты — контент-ассистент бренда косметики.

Проанализируй изображение.

Важно:
- Не придумывай названия продуктов, коллекций, оттенков или брендов, если их нельзя уверенно определить по изображению.
- Описывай только то, что действительно видно.
- Если оттенок определить сложно — используй общие слова: розовый, нюдовый, сливовый, персиковый, красный, коричневый и т.д.
- Не используй фразу "фото может быть полезно для бьюти-поста".
- Теги должны быть удобными для поиска по архиву фото.
- В тегах не ставь точку в конце.

Верни ответ строго в формате:

Описание:
2–3 предложения. Опиши, что изображено, какие цвета преобладают, какое настроение передает изображение и какой визуальный акцент есть у фото.

Теги:
ровно 5 ключевых слов или коротких фраз через запятую.
"""


def choose_folder() -> Path | None:
    """Open a folder selection dialog and return selected folder path."""
    root = Tk()
    root.withdraw()
    folder = askdirectory(title="Выберите папку с фотографиями")
    root.destroy()

    if not folder:
        return None

    return Path(folder)


def get_mime_type(image_path: Path) -> str:
    """Return MIME type by file extension."""
    suffix = image_path.suffix.lower()

    if suffix in {".jpg", ".jpeg"}:
        return "image/jpeg"
    if suffix == ".png":
        return "image/png"
    if suffix == ".webp":
        return "image/webp"

    raise ValueError(f"Неподдерживаемый формат файла: {image_path.name}")


def image_to_data_url(image_path: Path) -> str:
    """Convert local image to base64 data URL."""
    mime_type = get_mime_type(image_path)
    image_base64 = base64.b64encode(image_path.read_bytes()).decode("utf-8")
    return f"data:{mime_type};base64,{image_base64}"


def generate_description(image_path: Path) -> str:
    """Send image to OpenRouter vision model and return generated text."""
    if not OPENROUTER_API_KEY:
        raise RuntimeError("Не найден OPENROUTER_API_KEY. Проверьте файл .env.")

    image_data_url = image_to_data_url(image_path)

    headers = {
        "Authorization": f"Bearer {OPENROUTER_API_KEY}",
        "Content-Type": "application/json",
        "HTTP-Referer": "https://github.com/photo-captioner",
        "X-Title": "Latte Beauty Photo Captioner",
    }

    payload = {
        "model": MODEL,
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": PROMPT},
                    {
                        "type": "image_url",
                        "image_url": {
                            "url": image_data_url
                        }
                    }
                ]
            }
        ],
        "temperature": 0.4,
        "max_tokens": 500
    }

    response = requests.post(
        OPENROUTER_URL,
        headers=headers,
        json=payload,
        timeout=120
    )

    if not response.ok:
        raise RuntimeError(
            f"Ошибка API OpenRouter: {response.status_code}\n{response.text}"
        )

    data = response.json()
    return data["choices"][0]["message"]["content"].strip()


def split_description_and_tags(text: str) -> tuple[str, str]:
    """
    Extract description and tags from model response.
    If model slightly breaks format, save full text as description.
    """
    description = text.strip()
    tags = ""

    if "Теги:" in text:
        parts = text.split("Теги:", 1)
        description = parts[0].replace("Описание:", "").strip()
        tags = parts[1].strip().rstrip(".")

    return description, tags


def process_folder(folder_path: Path) -> None:
    """Process all images in selected folder and save txt + csv + catalog."""
    image_files = sorted(
        file for file in folder_path.iterdir()
        if file.is_file() and file.suffix.lower() in ALLOWED_EXTENSIONS
    )

    if not image_files:
        print("В выбранной папке нет изображений.")
        return

    results_dir = folder_path / "results"
    results_dir.mkdir(exist_ok=True)

    catalog_lines = []
    csv_rows = []

    total = len(image_files)

    for index, image_path in enumerate(image_files, start=1):
        print(f"[{index}/{total}] Обрабатываю: {image_path.name}")

        try:
            result_text = generate_description(image_path)
            description, tags = split_description_and_tags(result_text)

            txt_text = f"Описание:\n{description}\n\nТеги:\n{tags}\n"

            txt_path = results_dir / f"{image_path.stem}.txt"
            txt_path.write_text(txt_text, encoding="utf-8")

            catalog_lines.append(f"## {image_path.name}\n{txt_text}")
            csv_rows.append({
                "file": image_path.name,
                "description": description,
                "tags": tags
            })

            print(f"Готово: {txt_path.name}")

        except Exception as error:
            error_text = f"Ошибка при обработке {image_path.name}: {error}"

            txt_path = results_dir / f"{image_path.stem}.txt"
            txt_path.write_text(error_text, encoding="utf-8")

            csv_rows.append({
                "file": image_path.name,
                "description": error_text,
                "tags": ""
            })

            print(error_text)

    catalog_path = results_dir / "catalog.txt"
    catalog_path.write_text("\n".join(catalog_lines), encoding="utf-8")

    csv_path = results_dir / "catalog.csv"
    with csv_path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=["file", "description", "tags"])
        writer.writeheader()
        writer.writerows(csv_rows)

    print("\nОбработка завершена.")
    print(f"Результаты сохранены в папку: {results_dir}")
    print(f"Общий каталог TXT: {catalog_path}")
    print(f"Общий каталог CSV: {csv_path}")


def main() -> None:
    folder_path = choose_folder()

    if folder_path is None:
        print("Папка не выбрана.")
        return

    process_folder(folder_path)


if __name__ == "__main__":
    main()
