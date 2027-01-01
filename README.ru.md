# FrameRelay — локальный конвейер монтажа вертикальных роликов

FrameRelay собирает фото, видео, озвучку и текст в вертикальный ролик, синхронизируя длительности сцен с аудио. На выходе — мастер MP4, облегчённый телефонный MP4, обложка, SRT/VTT/ASS, JSON-таймлайн, технический отчёт и HTML-страница просмотра. Внешних API, ключей и платных вызовов нет. Нужен Python 3.10+ и установленный FFmpeg с libx264, AAC, libass и ffprobe.

## Запуск

```powershell
# Windows PowerShell, из папки проекта
$env:PYTHONPATH = "$PWD/src"
python -m framerelay demo ./demo-work
python -m framerelay build ./demo-work/project.json --out ./demo-work/output --preview
```

Linux/macOS: `export PYTHONPATH="$PWD/src"`, далее те же команды. Откройте `demo-work/output/review.html` в браузере. Демо содержит только синтетические тестовые сигналы для проверки таймингов, не речь.

## Своя серия

Сложите `01.png`, `01.wav`, `01.txt`, `02.mp4` и т.д. в отдельную папку, затем:

```bash
python -m framerelay scaffold ./my-shots
python -m framerelay plan ./my-shots/project.json
python -m framerelay build ./my-shots/project.json --out ./my-shots/output --resume
python -m framerelay audit ./my-shots/output/reel.mp4 --srt ./my-shots/output/captions.srt --deep
```

Основные возможности: формат 9:16, кроп/поля/размытие, анимация статичных кадров, паузы и хвосты, сохранение исходного звука или отдельная реплика, мягкие затемнения, нормализация звука, подложка из вашего файла, экспорт субтитров, проверка уровней, длины и расхождения A/V, проверка тишины/чёрных кадров. Точную речь, липсинк и генерацию персонажей версия 0.2 не делает. Автоматические субтитры рассчитаны по длительности аудио и длине текста; при точном тайминге передавайте готовый SRT.

Подробные поля и ограничения — в [README.md](README.md). Публичная публикация выполняется вручную после просмотра.

## Локальная студия и рендер в браузере (v0.2)

```powershell
python -m framerelay doctor
python -m framerelay serve --workspace ./my-projects --port 8765
```

Откройте `http://127.0.0.1:8765` на том же компьютере. Загрузите папку/JSON, укажите папку проекта относительно workspace (например `episode-01`), нажмите Queue render. Есть очередь, прогресс, отмена ещё не начатого задания, просмотр результатов. Очередь живёт до перезапуска, файлы сохраняются. Сервер слушает только локальный адрес; не выставляйте его в интернет.

```bash
python -m framerelay batch ep1/project.json ep2/project.json --out season --resume
python -m framerelay budget ep1/project.json --clip-seconds 6 --credits-per-clip 18 --attempts 2 --usable-fraction .85 --price-per-credit .63
```

Калькулятор учитывает длительность, ретейки и полезную часть генерации, но тариф вводится вручную. Никаких внешних запросов и автопубликации.
