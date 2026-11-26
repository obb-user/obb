# obb

**obb** — высокопроизводительная Python-библиотека для автоматизации действий, захвата экрана, компьютерного зрения и создания игровых/десктопных ботов под Windows.

---

## 🚀 Установка

```bash
pip install obb
```

Или локальная установка в режиме разработки:
```bash
git clone https://github.com/obb-org/obb.git
cd obb
pip install -e .
```

### Зависимости
* `mss` — мгновенный захват кадров экрана через DirectX/GDI
* `opencv-python` — поиск шаблонов, сопоставление изображений, маски
* `numpy` — математика и обработка матриц пикселей
* `pynput` — глобальный мониторинг и эмуляция ввода
* `pygetwindow` — управление окнами приложений Windows
* `pillow` — обработка графических форматов

---

## ⚡ Быстрый старт

```python
from obb import Bot, Screen, Mouse, Keyboard, Time, every, background, log

class FishingBot(Bot):
    def setup(self):
        log.info("Настройка бота перед запуском...")
        self.target_window = "Game Window"

    @every(0.5)
    def check_health(self):
        """Проверка здоровья 2 раза в секунду в отдельном потоке."""
        if Screen.find("templates/low_hp.png"):
            Keyboard.tap("1")

    def loop(self):
        """Основной цикл бота."""
        point = Screen.find("templates/fish_float.png")
        if point:
            Mouse.click(point)
            self.sleep(2.0)
        else:
            self.sleep(0.2)

    def teardown(self):
        log.info("Очистка и завершение работы бота.")

if __name__ == "__main__":
    bot = FishingBot("Рыбак")
    bot.run()
```

---

## 📚 Основные модули

### 1. `Screen` (Компьютерное зрение и захват экрана)
* `Screen.size() -> tuple[int, int]` — разрешение основного монитора.
* `Screen.shot(region=None) -> np.ndarray` — сверхбыстрый снимок экрана или заданной области.
* `Screen.find(template, confidence=0.8, region=None) -> Point | None` — поиск шаблона на экране.
* `Screen.find_all(template, confidence=0.8, region=None) -> list[Point]` — поиск всех совпадений.
* `Screen.pixel(point) -> Color` — получение цвета пикселя по координатам.
* `Screen.wait(template, timeout=10.0, interval=0.5) -> Point | None` — ожидание появления картинки.

### 2. `Mouse` (Управление мышью)
* `Mouse.position() -> Point` — текущие координаты курсора.
* `Mouse.move(x, y, smooth=False, duration=0.2)` — перемещение мыши (мгновенное или плавное человекоподобное).
* `Mouse.click(point_or_x=None, y=None, button='left')` — клик мышью.
* `Mouse.double_click(point=None)` — двойной клик.
* `Mouse.down(button='left')` / `Mouse.up(button='left')` — зажатие и отпускание.
* `Mouse.drag(start, end, duration=0.5)` — перетаскивание курсора.
* `Mouse.scroll(clicks)` — прокрутка колесика.

### 3. `Keyboard` (Управление клавиатурой)
* `Keyboard.press(key)` / `Keyboard.release(key)` — зажатие и отпускание клавиши.
* `Keyboard.tap(key, delay=0.05)` — одиночное нажатие с задержкой.
* `Keyboard.write(text, delay=0.02)` — печать текста.
* `Keyboard.hotkey("ctrl", "c")` — выполнение комбинации клавиш.

### 4. `Bot` (Архитектура и жизненный цикл)
* `setup()` — выполняется один раз перед стартом.
* `loop()` — основной повторяющийся цикл бота.
* `teardown()` — вызывается при остановке бота.
* `self.sleep(seconds)` — прерываемый сон (моментально реагирует на `stop()`).
* `@every(interval)` — декоратор для создания периодических фоновых задач.
* `@background` — декоратор для параллельных бесконечных воркеров.
* `stop()` — корректная остановка бота.

### 5. `Window` (Окна Windows)
* `Window.find(title) -> Window | None` — поиск окна по заголовку.
* `Window.activate()` — перевод окна на передний план.
* `Window.move(x, y, width, height)` — изменение размеров и положения окна.
* `Window.get_rect() -> Region` — координаты окна.

### 6. `Time` (Тайминги)
* `Time.sleep(seconds)` — базовая задержка.
* `Time.random_sleep(min_s, max_s)` — случайная задержка.
* `Time.cooldown(name, duration) -> bool` — проверка перезарядки действий.

### 7. `Overlay` (Отрисовка оверлея поверх экрана)
* `Overlay.draw_rect(region, color, duration)` — визуальная рамка вокруг цели.
* `Overlay.draw_text(point, text, color, duration)` — плавающий текст на экране.
* `Overlay.clear_all()` — сброс всех элементов оверлея.

### 8. `Game` (Игровые интеграции и телеметрия)
* `Game.gta5` / `Game.GTA5` — модуль взаимодействия с GTA V / FiveM / Region MP через память процесса.
* `gta.is_running` / `gta.connect()` — статус и подключение к процессу игры.
* `gta.player.pos` / `gta.pos` -> `Point3D(x, y, z)` — трёхмерные мировые координаты.
* `gta.player.heading` / `gta.heading` — текущий угол поворота персонажа (0.0–360.0°).
* `gta.player.compass` / `gta.compass` — сторона света ('N', 'NE', 'E', 'SE', 'S', 'SW', 'W', 'NW').
* `gta.player.speed` / `gta.player.speed_kmh` — мгновенная скорость перемещения (м/с и км/ч).
* `gta.player.health` / `gta.player.health_percent` — здоровье (числовые HP и шкала 0–100%).
* `gta.player.armor` — уровень брони (0–100).
* `gta.player.stamina` — запас выносливости для бега.
* `gta.player.is_alive` / `gta.player.is_dead` — статус жизни персонажа.
* `gta.player.in_vehicle` — флаг нахождения в транспорте (`True` / `False`).
* `gta.player.vehicle` -> `Vehicle` — телеметрия автомобиля (`body_health`, `engine_health`, `petrol_tank_health`, `speed_kmh`).
* `gta.world.get_objects(radius=None, hashes=None)` — поиск декораций, грибов, руды, пропов вокруг игрока.
* `gta.world.get_pickups(radius=None, hashes=None)` — поиск лежащего оружия, денег, лута и аптечек.
* `gta.world.get_all(radius=None, hashes=None)` — комбинированный поиск объектов и лута, отсортированный по дистанции.
* `gta.world.find_nearest(hashes, max_distance=None)` -> `WorldObject | None` — поиск ближайшего целевого объекта по хешу модели.
* `gta.camera.heading` / `gta.camera.yaw` — горизонтальный угол направления камеры (0.0–360.0°).
* `gta.camera.pitch` — вертикальный угол наклона камеры (−90.0°..+90.0°).
* `gta.camera.compass` — сторона света, куда смотрит камера.
* `gta.camera.forward` — нормализованный 3D-вектор взгляда камеры `(fx, fy, fz)`.

---

## 📄 Лицензия

MIT License.
