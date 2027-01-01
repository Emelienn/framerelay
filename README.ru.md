# FrameRelay — локальный конвейер монтажа вертикальных роликов

FrameRelay собирает фото, видео, озвучку и текст в вертикальный ролик, синхронизируя длительности сцен с аудио. На выходе — мастер MP4, облегчённый телефонный MP4, обложка, SRT/VTT/ASS, JSON/CSV-таймлайн, технический отчёт и HTML-страница просмотра. Внешних API, ключей и платных вызовов нет. Нужен Python 3.10+ и установленный FFmpeg с libx264, AAC, libass и ffprobe.

## Запуск

```powershell
# Windows PowerShell, из папки проекта
$env:PYTHONPATH = "$PWD/src"
python -m framerelay demo ./demo-work
python -m framerelay build ./demo-work/project.json --out ./demo-work/output --preview
```

Linux/macOS: `export PYTHONPATH="$PWD/src"`, далее те же команды. Откройте `demo-work/output/review.html` в браузере. Демо содержит только синтетические тестовые сигналы для проверки таймингов, не речь. Повторный запуск `demo` требует новой папки, чтобы не перезаписывать файлы.

## Своя серия

Сложите `01.png`, `01.wav`, `01.txt`, `02.mp4` и т.д. в отдельную папку, затем:

```bash
python -m framerelay scaffold ./my-shots
python -m framerelay plan ./my-shots/project.json
python -m framerelay build ./my-shots/project.json --out ./my-shots/output --resume
python -m framerelay audit ./my-shots/output/reel.mp4 --srt ./my-shots/output/captions.srt --deep
```

Основные возможности: формат 9:16, кроп/поля/размытие, анимация статичных кадров, паузы и хвосты, сохранение исходного звука или отдельная реплика, мягкие затемнения, нормализация звука, подложка из вашего файла, экспорт субтитров, проверка уровней, длины и расхождения A/V, проверка тишины/чёрных кадров. Точную речь, липсинк и генерацию персонажей версия 0.3 не делает. Автоматические субтитры рассчитаны по длительности аудио и длине текста; при точном тайминге передавайте готовый SRT.

Подробные поля и ограничения — в [README.md](README.md). Публичная публикация выполняется вручную после просмотра.

## Локальная студия и рендер в браузере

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


## Единая дорожка диалогов (v0.3)

Если сначала собрали озвучку и расставили точные субтитры в локальном редакторе, можно не резать дорожку заново на отдельные сцены. Подойдёт PCM16 WAV 48 кГц, моно/стерео, и UTF-8 SRT (например `master.wav` и `dialogue.srt` из AudioSeam). Поместите их внутрь папки серии:

```bash
python -m framerelay attach-dialogue ./episode/project.json --audio ./episode/audio/master.wav --srt ./episode/audio/dialogue.srt --out ./episode/locked.json --preserve-levels
python -m framerelay edit-sheet ./episode/locked.json --out ./episode/shot-marks.csv
python -m framerelay build ./episode/locked.json --out ./episode/output --preview
```

Исходный JSON и медиа не изменятся: создаётся новый `locked.json`. Старые длительности сцен фиксируются по целым кадрам. Если раньше были отдельные реплики или звук видео, замену разрешает только `--replace-shot-audio`. Если мастер длиннее кадрового плана, по умолчанию операция остановится: `--extend-last` добавит минимальное число целых кадров последней сцене. Если короче, хвост будет дополнен тишиной. `--preserve-levels` отключает нормализацию громкости, но итоговый AAC остаётся сжатием с потерями. Промежуточный PCM WAV сохраняет сэмплы стерео при 0 дБ, моно дублируется в два канала. Проверяется точное количество сэмплов, а клиппинг после изменения усиления отмечается в QC.

При ручном редактировании задайте `dialogue_audio`, `subtitles.srt`, явные длительности каждой сцены. Уберите отдельные `voice`, `audio_start`, `voice_delay`, `gain_db`, `tail` и выключите `use_source_audio` для видео со звуком. Студия умеет подготовить такие настройки. CSV-таблица содержит границы кадров и 48-кГц сэмплов, с нулевой нумерацией и исключающей конечной границей. Это универсальная таблица для передачи монтажёру, не проект конкретного стороннего редактора.

Формат WAV и SRT открыт, установка AudioSeam не обязательна. Можно также передать отдельный WAV для каждого кадрированного шота через обычное поле `voice`. Это инструмент точного технического монтажа, не распознавание речи и не липсинк.

## Связанный рабочий процесс

[AudioSeam](https://github.com/Emelienn/audioseam) собирает диалог, [SceneCheck](https://github.com/Emelienn/scenecheck) проверяет исходные кадры, FrameRelay собирает финальный ролик, а [ReelSignal](https://github.com/Emelienn/reelsignal) сравнивает выгруженную статистику после ручной публикации. [Воспроизводимая демонстрация](STUDIO_WORKFLOW.md) использует только синтетические материалы.
