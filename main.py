import asyncio
import os
import ipaddress
import socket
import html
import aiohttp
import phonenumbers
import subprocess
from phonenumbers import geocoder
from threading import Thread
from flask import Flask
from aiogram import Bot, Dispatcher, types
from aiogram.filters import Command
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton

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
    text = (
        "🕵️‍♂️ <b>Добро пожаловать в OSINT-Бот!</b>\n\n"
        "Я помогу найти информацию по IP, домену, номеру телефона или никнейму.\n\n"
        "🔍 <b>Что я умею:</b>\n"
        "• Искать геолокацию по IP и домену\n"
        "• Определять страну и оператора по номеру телефона\n"
        "• Искать никнейм в социальных сетях\n\n"
        "📌 <b>Примеры запросов:</b>\n"
        "<code>8.8.8.8</code>\n"
        "<code>vk.com</code>\n"
        "<code>+79991234567</code>\n"
        "<code>@username</code>\n\n"
        "Просто отправь мне данные, и я всё сделаю!"
    )
    await message.answer(text, parse_mode="HTML")

@dp.message()
async def handle_message(message: types.Message):
    if not message.text:
        await message.answer("⚠️ Пожалуйста, отправь текстовое сообщение.")
        return

    text = message.text.strip()

    # --- 1. Поиск по номеру телефона ---
    if text.startswith('+') and any(char.isdigit() for char in text):
        try:
            parsed_num = phonenumbers.parse(text, None)
            if phonenumbers.is_valid_number(parsed_num):
                country = geocoder.description_for_number(parsed_num, 'ru')
                operator = phonenumbers.carrier.name_for_number(parsed_num, 'ru')
                response = (
                    f"┌ 📞 <b>Информация о номере</b>\n"
                    f"├ Номер: <code>{html.escape(text)}</code>\n"
                    f"├ 🌍 Страна: <b>{country or 'Неизвестно'}</b>\n"
                    f"└ 📡 Оператор: {operator or 'Неизвестно'}"
                )
                await message.answer(response, parse_mode="HTML")
                return
            else:
                await message.answer("❌ Некорректный номер телефона.")
                return
        except phonenumbers.NumberParseException:
            await message.answer("❌ Не удалось распознать номер. Используй формат <code>+79991234567</code>.", parse_mode="HTML")
            return

    # --- 2. Поиск по никнейму (через Sherlock) ---
    if text.startswith('@') or (text.isalnum() and len(text) < 30 and '.' not in text and not text.isdigit()):
        username = text.lstrip('@')
        status_msg = await message.answer(f"⏳ <i>Ищу никнейм '{html.escape(username)}' в социальных сетях...</i>", parse_mode="HTML")
        
        try:
            # Запускаем Sherlock через subprocess
            process = await asyncio.create_subprocess_exec(
                'sherlock', username, '--output', f'{username}.txt', '--print-found',
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
            )
            await process.communicate()
            
            # Читаем результат
            try:
                with open(f'{username}.txt', 'r', encoding='utf-8') as f:
                    result = f.read()
                if result.strip():
                    await status_msg.delete()
                    await message.answer(f"✅ <b>Найдено для '{html.escape(username)}':</b>\n\n<pre>{html.escape(result[:3000])}</pre>", parse_mode="HTML")
                else:
                    await status_msg.delete()
                    await message.answer(f"🤷‍♂️ По никнейму '{html.escape(username)}' ничего не найдено.")
            except FileNotFoundError:
                await status_msg.delete()
                await message.answer("⚠️ Ошибка: не удалось создать файл с результатами.")
                
        except Exception as e:
            await status_msg.delete()
            await message.answer(f"⚠️ <b>Ошибка при поиске по никнейму.</b>\nДетали: <code>{html.escape(str(e))}</code>", parse_mode="HTML")
        return

    # --- 3. Поиск по IP / домену (наш старый добрый код) ---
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
            await message.answer("🔒 Это приватный (локальный) IP.")
            return
        target_ip = text
    except ValueError:
        try:
            target_ip = socket.gethostbyname(text)
            is_domain = True
        except socket.gaierror:
            await message.answer("❌ Не похоже ни на IP, ни на домен, ни на телефон, ни на ник. Попробуй еще раз.", parse_mode="HTML")
            return

    status_msg = await message.answer(f"⏳ <i>Сканирую {html.escape(text)}...</i>", parse_mode="HTML")
    
    try:
        url = f"https://ipwho.is/{target_ip}"
        async with aiohttp.ClientSession() as session:
            async with session.get(url) as response:
                data = await response.json()

        if not data.get("success", True):
            await status_msg.delete()
            await message.answer(f"⚠️ Не удалось найти информацию об IP <code>{target_ip}</code>.", parse_mode="HTML")
            return

        country_name = data.get("country", "Неизвестно")
        city = data.get("city", "Неизвестно")
        region = data.get("region", "Неизвестно")
        org = data.get("connection", {}).get("isp", "Неизвестно")
        timezone = data.get("timezone", {}).get("id", "Неизвестно")
        lat = data.get("latitude")
        lon = data.get("longitude")
        flag = data.get("flag", {}).get("emoji", "🏴‍☠️")

        response_text = f"┌ 🎯 <b>Результат поиска</b>\n"
        response_text += f"├ Запрос: <code>{html.escape(text)}</code>\n"
        if is_domain:
            response_text += f"├ IP: <code>{target_ip}</code>\n"
        response_text += f"├ {flag} Страна: <b>{country_name}</b>\n"
        response_text += f"├ 🏙 Город: <b>{city}</b>\n"
        response_text += f"├ 🗺 Регион: {region}\n"
        response_text += f"├ 🏢 Провайдер: {org}\n"
        response_text += f"└ ⏰ Часовой пояс: {timezone}"

        g_maps_url = f"https://www.google.com/maps?q={lat},{lon}"
        y_maps_url = f"https://yandex.ru/maps/?text={lat},{lon}"
        
        keyboard = InlineKeyboardMarkup(inline_keyboard=[
            [
                InlineKeyboardButton(text="🌍 Google Maps", url=g_maps_url),
                InlineKeyboardButton(text="🗺 Яндекс Карты", url=y_maps_url)
            ]
        ])
        
        await status_msg.delete()
        await message.answer(response_text, parse_mode="HTML", reply_markup=keyboard)
            
    except Exception as e:
        await status_msg.delete()
        await message.answer(f"⚠️ <b>Ошибка при запросе к API.</b>\nДетали: <code>{html.escape(str(e))}</code>", parse_mode="HTML")

async def main():
    print("Бот запущен...")
    await dp.start_polling(bot)

if __name__ == "__main__":
    keep_alive()
    asyncio.run(main())