import asyncio
import os
import ipaddress
import socket
import html
from threading import Thread
from flask import Flask
from aiogram import Bot, Dispatcher, types
from aiogram.filters import Command
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from ipyapi import AsyncIPyAPI

# --- Веб-сервер для UptimeRobot ---
app = Flask('')

@app.route('/')
def home():
    return "Бот работает 24/7!"

def run():
    app.run(host='0.0.0.0', port=8080)

def keep_alive():
    t = Thread(target=run)
    t.start()

# --- Настройки бота ---
BOT_TOKEN = os.getenv("BOT_TOKEN")
bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

@dp.message(Command("start"))
async def start(message: types.Message):
    # Используем HTML для красивого форматирования
    text = (
        "🕵️‍♂️ <b>Добро пожаловать в OSINT-Бот!</b>\n\n"
        "Я помогу найти информацию по IP-адресу или домену.\n\n"
        "🔍 <b>Что я умею:</b>\n"
        "• Искать геолокацию и провайдера\n"
        "• Определять IP по доменному имени\n"
        "• Показывать точку на картах\n\n"
        "📌 <b>Примеры запросов:</b>\n"
        "<code>8.8.8.8</code>\n"
        "<code>vk.com</code>\n"
        "<code>http://ya.ru</code>\n\n"
        "Просто отправь мне данные, и я всё сделаю!"
    )
    await message.answer(text, parse_mode="HTML")

@dp.message()
async def handle_ip(message: types.Message):
    if not message.text:
        await message.answer("⚠️ Пожалуйста, отправь текстовое сообщение с IP или доменом.")
        return

    text = message.text.strip()
    
    if len(text) > 250:
        await message.answer("❌ Слишком длинное сообщение. Похоже, это не IP и не домен.")
        return

    # Очистка от протоколов и путей
    if text.startswith("http://"):
        text = text[7:]
    elif text.startswith("https://"):
        text = text[8:]
    text = text.split('/')[0] 

    target_ip = None
    is_domain = False

    try:
        ip_obj = ipaddress.ip_address(text)
        if ip_obj.is_private:
            await message.answer("🔒 Это приватный (локальный) IP. Я могу искать только публичные адреса.")
            return
        target_ip = text
    except ValueError:
        try:
            target_ip = socket.gethostbyname(text)
            is_domain = True
        except socket.gaierror:
            await message.answer("❌ Это не похоже ни на IP, ни на домен. Попробуй формат: <code>8.8.8.8</code> или <code>vk.com</code>", parse_mode="HTML")
            return

    # Отправляем статус и сохраняем его ID, чтобы потом удалить
    status_msg = await message.answer(f"⏳ <i>Сканирую {html.escape(text)}...</i>", parse_mode="HTML")
    
    try:
        async with AsyncIPyAPI() as client:
            loc = await client.get_location(target_ip)
            
            # Генерируем флаг
            country_code = loc.country_code.lower() if loc.country_code else "un"
            flag = "".join(chr(127397 + ord(c)) for c in country_code.upper())
            
            # Форматируем ответ в виде красивой карточки (HTML)
            response_text = f"┌ 🎯 <b>Результат поиска</b>\n"
            response_text += f"├ Запрос: <code>{html.escape(text)}</code>\n"
            
            if is_domain:
                response_text += f"├ IP: <code>{target_ip}</code>\n"
                
            response_text += f"├ {flag} Страна: <b>{loc.country_name}</b>\n"
            response_text += f"├ 🏙 Город: <b>{loc.city}</b>\n"
            response_text += f"├ 🗺 Регион: {loc.region}\n"
            response_text += f"├ 🏢 Провайдер: {loc.org}\n"
            response_text += f"└ ⏰ Часовой пояс: {loc.timezone}"

            # Красивые кнопки для карт
            g_maps_url = f"https://www.google.com/maps?q={loc.latitude},{loc.longitude}"
            y_maps_url = f"https://yandex.ru/maps/?text={loc.latitude},{loc.longitude}"
            
            keyboard = InlineKeyboardMarkup(inline_keyboard=[
                [
                    InlineKeyboardButton(text="🌍 Google Maps", url=g_maps_url),
                    InlineKeyboardButton(text="🗺 Яндекс Карты", url=y_maps_url)
                ]
            ])
            
            # Удаляем сообщение "Сканирую..."
            await status_msg.delete()
            
            # Отправляем красивый результат
            await message.answer(response_text, parse_mode="HTML", reply_markup=keyboard)
            
    except Exception as e:
        await status_msg.delete()
        await message.answer(f"⚠️ <b>Ошибка при запросе к API.</b>\nВозможно, превышен лимит запросов.\nДетали: <code>{html.escape(str(e))}</code>", parse_mode="HTML")

async def main():
    print("Бот запущен...")
    await dp.start_polling(bot)

if __name__ == "__main__":
    keep_alive()
    asyncio.run(main())