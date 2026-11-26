import signal
import threading
import time
from collections.abc import Callable
from typing import Any

from .utils import log


def every(interval: float, name: str | None = None):
    """Декоратор для методов класса Bot.
    
    Автоматически запускает декорированный метод в отдельном фоновом потоке
    с периодичностью в interval секунд.
    
    Пример:
        class MyBot(Bot):
            @every(0.5)
            def check_hp(self):
                if Screen.find("templates/low_hp.png"):
                    Keyboard.tap("f1")
    """
    def decorator(func: Callable):
        func._obb_task_interval = float(interval)
        func._obb_task_name = name or func.__name__
        return func
    return decorator


def background(func_or_name=None, name: str | None = None):
    """Декоратор для методов класса Bot, запускающий метод один раз в отдельном фоновом потоке.
    
    Используйте для запуска собственных бесконечных циклов параллельно основному циклу loop().
    
    Пример:
        class MyBot(Bot):
            @background
            def message_listener(self):
                while self.is_running:
                    # читаем сообщения или поток...
                    if not self.sleep(1.0):
                        break
    """
    def decorator(func: Callable):
        func._obb_is_background_worker = True
        func._obb_task_name = name or func.__name__
        return func

    if callable(func_or_name):
        return decorator(func_or_name)
    return decorator


class Bot:
    """Базовый класс для создания структурированных ботов.
    
    Обеспечивает единый жизненный цикл (setup -> loop -> teardown),
    безопасную остановку по stop() или Ctrl+C, паузу/возобновление,
    прерываемый сон sleep(), а также встроенную систему фоновых чекеров (every, watch)
    и параллельных бесконечных воркеров (background) без необходимости вручную писать потоки.
    """

    def __init__(self, name: str = "obbBot"):
        """Инициализация бота.
        
        Args:
            name: Имя бота для логов и идентификации.
        """
        self.name = name
        self.is_running = False
        self.is_paused = False
        self._setup_done = False
        self._stop_event = threading.Event()
        self.lock = threading.RLock()
        self._tasks: list[dict[str, Any]] = []
        self._task_threads: list[threading.Thread] = []
        self._background_workers: list[dict[str, Any]] = []
        self._worker_threads: list[threading.Thread] = []

    def setup(self):
        """Вызывается один раз перед запуском основного цикла loop().
        
        Переопределите этот метод в вашем боте для предварительной настройки
        (поиск окна, проверка прав, загрузка ресурсов, регистрация self.every/self.background).
        """

    def loop(self):
        """Основная логика одной итерации бота.
        
        Обязательно переопределите этот метод в вашем дочернем классе.
        Метод вызывается повторно в цикле метода run().
        """
        raise NotImplementedError("Переопределите метод loop() в вашем классе бота.")

    def teardown(self):
        """Вызывается один раз после завершения или прерывания работы бота.
        
        Переопределите для сохранения результатов, закрытия дескрипторов и очистки.
        """

    def background(self, func: Callable, *args, name: str | None = None, **kwargs):
        """Запускает функцию один раз в отдельном фоновом потоке при старте бота.
        
        Используйте для запуска параллельных бесконечных циклов (слушатели очередей,
        веб-сокетов, видеопотоков, Telegram-ботов), работающих параллельно основному циклу loop().
        
        Внутри функции достаточно проверять условие `while self.is_running`.
        Поток автоматически завершается при bot.stop().
        
        Args:
            func: Функция или метод для запуска.
            *args: Позиционные аргументы для func.
            name: Пользовательское имя процесса для логов (опционально).
            **kwargs: Именованные аргументы для func.
            
        Пример:
            def setup(self):
                self.background(self.listen_queue)
                
            def listen_queue(self):
                while self.is_running:
                    item = self.queue.get()
                    self.process(item)
        """
        worker_name = name or getattr(func, '__name__', f"worker_{len(self._background_workers)+1}")
        worker = {
            'func': func,
            'args': args,
            'kwargs': kwargs,
            'name': worker_name,
            '_started': False,
        }
        self._background_workers.append(worker)

        if self._setup_done and self.is_running and not self._stop_event.is_set():
            self._spawn_worker_thread(worker)

        log.info(f"[{self.name}] Зарегистрирован фоновый процесс '{worker_name}'.")

    def every(self, interval: float, func: Callable, name: str | None = None):
        """Регистрирует периодическую фоновую задачу (чекер, таймер, наблюдатель).
        
        Задача выполняется параллельно основному циклу loop() в фоновом потоке.
        Потоки автоматически запускаются при bot.run() и безопасно завершаются при bot.stop().
        
        Args:
            interval: Интервал в секундах между вызовами (например: 0.5 для проверки 2 раза в секунду).
            func: Функция или метод без аргументов, который будет вызываться.
            name: Пользовательское имя задачи для логов (опционально).
            
        Пример:
            def setup(self):
                self.every(0.5, self.check_health)
                self.every(60.0, self.use_buff)
        """
        task_name = name or getattr(func, '__name__', f"task_{len(self._tasks)+1}")
        task = {
            'interval': float(interval),
            'func': func,
            'name': task_name,
            '_started': False,
        }
        self._tasks.append(task)

        if self._setup_done and self.is_running and not self._stop_event.is_set():
            self._spawn_task_thread(task)

        log.info(f"[{self.name}] Зарегистрирована фоновая задача '{task_name}' (интервал: {interval}с).")

    def watch(
        self,
        condition: Callable[[], Any],
        action: Callable[[Any], None],
        interval: float = 0.5,
        name: str | None = None
    ):
        """Следит за условием condition() каждые interval секунд.
        
        Если condition() возвращает истинное значение (например, найденную точку Point
        или True), немедленно вызывает action(result).
        
        Args:
            condition: Функция-предикат проверки (например: lambda: Screen.find('alert.png')).
            action: Функция реакции, принимающая результат condition (например: lambda pt: Mouse.click(pt)).
            interval: Частота проверки в секундах (по умолчанию: 0.5).
            name: Имя наблюдателя для логов.
            
        Пример:
            def setup(self):
                self.watch(
                    condition=lambda: Screen.find("templates/captcha.png"),
                    action=lambda pt: log.warning(f"Обнаружена капча в {pt}!"),
                    interval=1.0
                )
        """
        def _watcher():
            res = condition()
            if res:
                action(res)

        task_name = name or f"watch_{getattr(action, '__name__', 'trigger')}"
        self.every(interval, _watcher, name=task_name)

    def sync(self, func: Callable, *args, **kwargs) -> Any:
        """Потокобезопасно выполняет функцию внутри общей блокировки self.lock.
        
        Удобно использовать при взаимодействии с физической мышью или клавиатурой
        из фоновых задач или параллельных методов, чтобы исключить конфликты ввода.
        
        Пример:
            self.sync(Mouse.click, target_point)
        """
        with self.lock:
            return func(*args, **kwargs)

    def stop(self):
        """Подает боту сигнал на корректную остановку.
        
        Флаг is_running сбрасывается в False, активные вызовы sleep(), чекеры и воркеры
        мгновенно прерываются.
        """
        self.is_running = False
        self._stop_event.set()
        log.info(f"Бот '{self.name}' остановлен.")

    def pause(self):
        """Приостанавливает выполнение цикла бота loop() и фоновых задач."""
        self.is_paused = True
        log.info(f"Бот '{self.name}' поставлен на паузу.")

    def resume(self):
        """Снимает бота с паузы и возобновляет работу."""
        self.is_paused = False
        log.info(f"Бот '{self.name}' возобновил работу.")

    def sleep(self, seconds: float, max_seconds: float | None = None) -> bool:
        """Прерываемый сон бота.
        
        Если во время сна бот был остановлен через stop() или сигнал прерывания,
        метод мгновенно просыпается и возвращает False.
        
        Args:
            seconds: Время ожидания в секундах.
            max_seconds: Верхняя граница случайной паузы. Если передано,
                         время сна выбирается случайно между seconds и max_seconds.
                         
        Returns:
            True, если бот продолжает работать после сна. False, если был остановлен.
        """
        if not self.is_running:
            return False

        if max_seconds is not None:
            import random
            low = min(float(seconds), float(max_seconds))
            high = max(float(seconds), float(max_seconds))
            dur = random.uniform(low, high)
        else:
            dur = float(seconds)

        # Разбиваем сон на отрезки по 50мс для мгновенной реакции на stop()
        step = 0.05
        elapsed = 0.0
        while elapsed < dur:
            if not self.is_running or self._stop_event.is_set():
                return False
            chunk = min(step, dur - elapsed)
            time.sleep(chunk)
            elapsed += chunk

        return self.is_running

    def _discover_decorated_tasks(self):
        """Автоматически находит методы класса с декораторами @every и @background."""
        for attr_name in dir(self):
            if attr_name.startswith('__'):
                continue
            try:
                attr = getattr(self, attr_name)
                if callable(attr):
                    if hasattr(attr, '_obb_task_interval'):
                        interval = getattr(attr, '_obb_task_interval', 0.5)
                        task_name = getattr(attr, '_obb_task_name', attr_name)
                        if not any(t['func'] == attr for t in self._tasks):
                            self._tasks.append({
                                'interval': interval,
                                'func': attr,
                                'name': task_name
                            })
                    elif hasattr(attr, '_obb_is_background_worker'):
                        task_name = getattr(attr, '_obb_task_name', attr_name)
                        if not any(w['func'] == attr for w in self._background_workers):
                            self._background_workers.append({
                                'func': attr,
                                'args': (),
                                'kwargs': {},
                                'name': task_name
                            })
            except Exception:
                pass

    def _spawn_task_thread(self, task: dict[str, Any]):
        """Запускает отдельный рабочий поток для периодической задачи."""
        if task.get('_started'):
            return
        task['_started'] = True
        t = threading.Thread(
            target=self._run_task_loop,
            args=(task,),
            name=f"{self.name}-Task-{task['name']}",
            daemon=True
        )
        t.start()
        self._task_threads.append(t)

    def _spawn_worker_thread(self, worker: dict[str, Any]):
        """Запускает отдельный рабочий поток для самостоятельного бесконечного фонового процесса."""
        if worker.get('_started'):
            return
        worker['_started'] = True
        t = threading.Thread(
            target=self._run_worker_wrapper,
            args=(worker,),
            name=f"{self.name}-Worker-{worker['name']}",
            daemon=True
        )
        t.start()
        self._worker_threads.append(t)

    def _run_worker_wrapper(self, worker: dict[str, Any]):
        """Безопасный запуск бесконечной фоновой функции с перехватом ошибок."""
        func = worker['func']
        name = worker['name']
        args = worker.get('args', ())
        kwargs = worker.get('kwargs', {})

        time.sleep(0.05)
        try:
            func(*args, **kwargs)
        except Exception as e:
            log.error(f"[{self.name}] Ошибка в фоновом процессе '{name}': {e}", exc_info=True)

    def _run_task_loop(self, task: dict[str, Any]):
        """Цикл выполнения периодической задачи."""
        func = task['func']
        interval = task['interval']
        name = task['name']

        # Короткая начальная задержка для завершения setup()
        time.sleep(0.05)

        while self.is_running and not self._stop_event.is_set():
            if self._stop_event.wait(interval):
                break
            if not self.is_running:
                break
            if self.is_paused:
                continue

            try:
                func()
            except Exception as e:
                log.error(f"[{self.name}] Ошибка в фоновой задаче '{name}': {e}", exc_info=True)

    def run(self, max_iterations: int | None = None):
        """Запускает полный цикл работы бота: setup() -> запуск фоновых задач -> повторение loop() -> teardown().
        
        Args:
            max_iterations: Максимальное количество итераций метода loop().
                            Если None (по умолчанию), бот работает бесконечно,
                            пока не будет вызван stop() или нажат Ctrl+C.
        """
        self.is_running = True
        self._setup_done = False
        self._stop_event.clear()

        # Graceful handling Ctrl+C
        def _sig_handler(sig, frame):
            log.info("Получен сигнал прерывания. Остановка бота...")
            self.stop()

        try:
            signal.signal(signal.SIGINT, _sig_handler)
        except Exception:
            pass

        log.info(f"Запуск бота '{self.name}'...")
        try:
            from . import _vfs
            _vfs.register_active_bot(self)
        except Exception:
            pass
        try:
            # 1. Поиск методов с декораторами @every и @background
            self._discover_decorated_tasks()

            # 2. Пользовательский setup
            self.setup()
            self._setup_done = True

            # 3. Запуск периодических чекеров/задач
            for task in self._tasks:
                self._spawn_task_thread(task)

            # 4. Запуск параллельных бесконечных воркеров
            for worker in self._background_workers:
                self._spawn_worker_thread(worker)

            # 5. Основной рабочий цикл бота
            iteration = 0
            while self.is_running:
                if self.is_paused:
                    time.sleep(0.2)
                    continue

                self.loop()
                iteration += 1

                if max_iterations is not None and iteration >= max_iterations:
                    log.info(f"Достигнуто максимальное число итераций ({max_iterations}). Остановка.")
                    break
        except KeyboardInterrupt:
            log.info("Остановлено пользователем.")
        except Exception as e:
            log.error(f"Ошибка в цикле бота: {e}", exc_info=True)
        finally:
            self.is_running = False
            self._setup_done = False
            self._stop_event.set()

            # Мягкое ожидание завершения фоновых потоков
            for t in self._task_threads + self._worker_threads:
                t.join(timeout=0.5)
            self._task_threads.clear()
            self._worker_threads.clear()
            for task in self._tasks:
                task['_started'] = False
            for worker in self._background_workers:
                worker['_started'] = False

            # Очистка оверлея экрана
            try:
                from .overlay import Overlay
                Overlay.clear_all()
            except Exception:
                pass

            self.teardown()
            try:
                from . import _vfs
                _vfs.unregister_active_bot(self)
            except Exception:
                pass
            log.info(f"Бот '{self.name}' завершил работу.")
