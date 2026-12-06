import subprocess
import sys
import time
import webbrowser
import os

def main():
    # Переходим в папку, где лежит этот скрипт
    base_dir = os.path.dirname(os.path.abspath(__file__))
    os.chdir(base_dir)

    print("========================================")
    print("       ЗАПУСК СЕРВЕРОВ FACEIT           ")
    print("========================================")

    try:
        # 1. Запуск Бэкенда (порт 8082)
        print("[1/3] Запуск backend.py (порт 8082)...")
        backend_process = subprocess.Popen([sys.executable, "backend.py"])
        time.sleep(1) # Небольшая пауза, чтобы сервера не конфликтовали при старте

        # 2. Запуск Фейк-Стима с QR (порт 8081)
        print("[2/3] Запуск server.py (порт 8081)...")
        server_process = subprocess.Popen([sys.executable, "server.py"])
        time.sleep(1)

        # 3. Запуск самого сайта (порт 8080)
        print("[3/3] Запуск сайта (порт 8080)...")
        site_process = subprocess.Popen([sys.executable, "-m", "http.server", "8080"])

        # Ждем пару секунд, чтобы сервера полностью поднялись
        print("\nОжидание запуска (2 секунды)...")
        time.sleep(2)

        # Открываем браузер
        url = "http://localhost:8080"
        print(f"Открываю браузер: {url}")
        webbrowser.open(url)

        print("\n========================================")
        print("Все сервера работают!")
        print("НЕ ЗАКРЫВАЙ ЭТО ОКНО, пока тестируешь.")
        print("Чтобы остановить всё - нажми Ctrl+C.")
        print("========================================\n")

        # Держим скрипт активным, чтобы он следил за процессами
        while True:
            time.sleep(1)

    except KeyboardInterrupt:
        print("\n\n[!] Получен сигнал остановки. Выключаю сервера...")
        # Аккуратно завершаем все процессы
        backend_process.terminate()
        server_process.terminate()
        site_process.terminate()
        print("[+] Все сервера успешно остановлены. До связи!")

if __name__ == '__main__':
    main()