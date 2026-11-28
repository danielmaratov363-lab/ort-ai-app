import json
import os
import random

import streamlit as st
from google import genai
from google.genai import types

# ============================ НАСТРОЙКИ ============================
st.set_page_config(page_title="ORT AI", page_icon="🎓", layout="centered")

# Модели по порядку: если первая не отвечает (лимит/ошибка) — берётся следующая
MODELS = ["gemini-2.5-flash", "gemini-2.0-flash", "gemini-2.5-flash-lite"]

QUICK_TOPICS = {
    "➗ Дроби": "Объясни тему «Дроби» для ОРТ: правила и 2 примера с решением.",
    "📊 Проценты": "Объясни тему «Проценты» для ОРТ: 3 типа задач и примеры.",
    "🧮 Уравнения": "Объясни, как решать линейные и квадратные уравнения на ОРТ, с примерами.",
    "📐 Геометрия": "Дай основные формулы по геометрии для ОРТ и разбери 1 задачу.",
    "🧠 Логика": "Объясни приёмы решения логических задач и последовательностей на ОРТ.",
    "🔤 Аналогии": "Объясни, как решать задания на аналогии на ОРТ, с примерами.",
}


# ============================ ИИ-КЛИЕНТ ============================
@st.cache_resource
def get_client():
    key = None
    try:
        key = st.secrets["GEMINI_API_KEY"]
    except Exception:
        key = os.environ.get("GEMINI_API_KEY")
    if not key:
        return None
    return genai.Client(api_key=key)


def build_system_prompt(lang: str, style: str) -> str:
    lang_rule = (
        "Отвечай на кыргызском языке (кыргызча)."
        if lang == "Кыргызча"
        else "Отвечай на русском языке."
    )
    style_rule = (
        "Объясняй максимально подробно, по шагам, с мини-проверкой в конце."
        if style == "Подробно"
        else "Объясняй кратко: только суть, формулы и итоговый ответ."
    )
    return f"""Ты — дружелюбный репетитор для подготовки к ОРТ (Общереспубликанское тестирование, Кыргызстан).
{lang_rule}
{style_rule}

Правила:
1. Решай задачу по шагам, каждый шаг — одна короткая строка.
2. Формулы пиши в LaTeX: $...$ для строчных и $$...$$ для отдельных.
3. В конце всегда пиши «✅ Ответ: ...» и, если это тест, укажи букву/вариант.
4. Покажи типичную ошибку, которую делают на ОРТ, и быстрый способ проверки ответа.
5. Если на фото несколько заданий — реши их по очереди. Если фото нечёткое — попроси переснять.
6. Если вопрос не про учёбу или ОРТ — вежливо верни разговор к подготовке.
7. Если ты не уверен в ответе — честно скажи об этом, не выдумывай.
8. В конце предложи 1 похожую задачу для самостоятельной тренировки (без ответа)."""


def build_contents(messages):
    contents = []
    for m in messages[-10:]:
        parts = []
        if m.get("image"):
            parts.append(types.Part.from_bytes(data=m["image"], mime_type=m["mime"]))
        parts.append(types.Part.from_text(text=m["text"] or "Реши это задание на фото."))
        contents.append(types.Content(role="user" if m["role"] == "user" else "model", parts=parts))
    return contents


def stream_answer(client, messages, system):
    """Генератор текста для st.write_stream с запасными моделями."""
    last_error = None
    for model in MODELS:
        started = False
        try:
            stream = client.models.generate_content_stream(
                model=model,
                contents=build_contents(messages),
                config=types.GenerateContentConfig(system_instruction=system, temperature=0.3),
            )
            for chunk in stream:
                if chunk.text:
                    started = True
                    yield chunk.text
            return
        except Exception as e:  # noqa: BLE001
            last_error = e
            if started:  # уже выдали часть ответа — не дублируем
                yield "\n\n⚠️ Ответ прервался. Попробуй ещё раз."
                return
    yield f"⚠️ ИИ сейчас недоступен. Попробуй через минуту.\n\n`{last_error}`"


def ask_once(client, prompt, system="", json_mode=False):
    last_error = None
    for model in MODELS:
        try:
            cfg = types.GenerateContentConfig(
                system_instruction=system or None,
                temperature=0.5,
                response_mime_type="application/json" if json_mode else None,
            )
            r = client.models.generate_content(model=model, contents=prompt, config=cfg)
            return r.text
        except Exception as e:  # noqa: BLE001
            last_error = e
    raise RuntimeError(last_error)


# ============================ БАЗА ВОПРОСОВ ============================
def Q(topic, q, options, answer, explain):
    return {"topic": topic, "q": q, "options": options, "answer": answer, "explain": explain}


QUESTION_BANK = [
    Q("Дроби", "Вычислите: $\\frac{3}{4}+\\frac{1}{6}$", ["$\\frac{4}{10}$", "$\\frac{11}{12}$", "$\\frac{5}{6}$", "$\\frac{7}{12}$"], 1,
      "Общий знаменатель 12: $\\frac{9}{12}+\\frac{2}{12}=\\frac{11}{12}$."),
    Q("Дроби", "Найдите $\\frac{2}{3}$ от числа 45.", ["15", "20", "30", "35"], 2,
      "$45:3\\cdot 2 = 15\\cdot 2 = 30$."),
    Q("Дроби", "Вычислите: $\\frac{1}{2}:\\frac{1}{4}$", ["$\\frac{1}{8}$", "2", "$\\frac{1}{2}$", "4"], 1,
      "Деление — умножение на обратную дробь: $\\frac{1}{2}\\cdot 4 = 2$."),
    Q("Дроби", "Вычислите: $0{,}6\\cdot 0{,}5$", ["0,03", "0,3", "3", "0,11"], 1,
      "$6\\cdot5=30$, после запятой 2 знака → $0{,}30 = 0{,}3$."),
    Q("Проценты", "Найдите 20% от 450.", ["80", "90", "100", "120"], 1,
      "$450\\cdot0{,}2 = 90$."),
    Q("Проценты", "Товар стоил 1200 сом. Скидка 25%. Какая новая цена?", ["300 сом", "800 сом", "900 сом", "1500 сом"], 2,
      "$1200\\cdot0{,}75 = 900$ (или $1200-300$)."),
    Q("Проценты", "Увеличьте число 40 на 25%.", ["45", "50", "55", "65"], 1,
      "$40\\cdot1{,}25 = 50$."),
    Q("Проценты", "Сколько процентов составляет 15 от 60?", ["15%", "20%", "25%", "40%"], 2,
      "$\\frac{15}{60}\\cdot100 = 25\\%$."),
    Q("Алгебра", "Решите уравнение: $2x+7=19$", ["5", "6", "12", "13"], 1,
      "$2x = 12 \\Rightarrow x = 6$."),
    Q("Алгебра", "Если $a+b=5$ и $ab=6$, чему равно $a^2+b^2$?", ["11", "13", "25", "31"], 1,
      "$a^2+b^2=(a+b)^2-2ab=25-12=13$."),
    Q("Алгебра", "Среднее арифметическое чисел 4, 8, 12, 16 равно:", ["8", "9", "10", "12"], 2,
      "Сумма $=40$, делим на 4: $10$."),
    Q("Геометрия", "Катеты прямоугольного треугольника 6 и 8. Найдите гипотенузу.", ["10", "12", "14", "$\\sqrt{14}$"], 0,
      "$\\sqrt{36+64}=\\sqrt{100}=10$."),
    Q("Геометрия", "Стороны прямоугольника 8 и 5. Чему равен периметр?", ["26", "40", "13", "30"], 0,
      "$P=2(8+5)=26$ (40 — это площадь)."),
    Q("Задачи", "Поезд проехал 180 км за 3 часа. Какова скорость?", ["50 км/ч", "60 км/ч", "540 км/ч", "70 км/ч"], 1,
      "$v = S:t = 180:3 = 60$."),
    Q("Задачи", "3 тетради стоят 45 сом. Сколько стоят 7 таких тетрадей?", ["95", "105", "115", "135"], 1,
      "Одна тетрадь — 15 сом, $15\\cdot7=105$."),
    Q("Логика", "Продолжите ряд: 2, 6, 18, 54, ...", ["108", "162", "216", "72"], 1,
      "Каждое число умножается на 3: $54\\cdot3=162$."),
    Q("Логика", "Продолжите ряд: 1, 4, 9, 16, ...", ["20", "24", "25", "36"], 2,
      "Это квадраты: $1^2,2^2,3^2,4^2$, далее $5^2=25$."),
    Q("Логика", "Айбек старше Бека, Бек старше Нурлана. Кто самый младший?", ["Айбек", "Бек", "Нурлан", "Нельзя определить"], 2,
      "Айбек > Бек > Нурлан, значит самый младший — Нурлан."),
    Q("Аналогии", "Врач : больница = учитель : ?", ["ученик", "школа", "книга", "урок"], 1,
      "Связь «профессия — место работы»: учитель работает в школе."),
]
TOPICS = sorted({q["topic"] for q in QUESTION_BANK})


# ============================ СОСТОЯНИЕ ============================
def init_state():
    defaults = {
        "messages": [],
        "uploader_key": 0,
        "pending": None,
        "quiz": [],
        "quiz_submitted": False,
        "quiz_answers": {},
        "stats": {},  # тема -> [верно, всего]
        "quiz_id": 0,
        "review": None,
    }
    for k, v in defaults.items():
        st.session_state.setdefault(k, v)


init_state()
client = get_client()

# ============================ БОКОВАЯ ПАНЕЛЬ ============================
with st.sidebar:
    st.header("⚙️ Настройки")
    lang = st.radio("Язык ответов", ["Русский", "Кыргызча"], horizontal=True)
    style = st.radio("Стиль объяснения", ["Подробно", "Кратко"], horizontal=True)
    if st.button("🧹 Очистить чат", use_container_width=True):
        st.session_state.messages = []
        st.session_state.uploader_key += 1
        st.rerun()

    st.divider()
    st.subheader("📈 Мой прогресс")
    if st.session_state.stats:
        total_ok = sum(v[0] for v in st.session_state.stats.values())
        total_all = sum(v[1] for v in st.session_state.stats.values())
        st.metric("Общий результат", f"{round(100 * total_ok / total_all)}%", f"{total_ok}/{total_all}")
        for topic, (ok, total) in sorted(st.session_state.stats.items()):
            st.caption(f"{topic}: {ok}/{total}")
            st.progress(ok / total)
        weakest = min(st.session_state.stats.items(), key=lambda kv: kv[1][0] / kv[1][1])
        st.info(f"Слабая тема: **{weakest[0]}** — потренируйся ещё.")
    else:
        st.caption("Пройди тест — здесь появится статистика.")

# ============================ ШАПКА ============================
st.title("🎓 ORT AI")
st.caption("Твой ИИ-помощник для подготовки к ОРТ")

if client is None:
    st.error(
        "Не найден ключ `GEMINI_API_KEY`. Добавь его в Streamlit → Settings → Secrets:\n\n"
        '`GEMINI_API_KEY = "твой_ключ"`'
    )

tab_chat, tab_tests = st.tabs(["💬 ИИ-репетитор", "📝 Тесты ОРТ"])

# ============================ ВКЛАДКА: РЕПЕТИТОР ============================
with tab_chat:
    st.subheader("Задай вопрос или отправь фото")

    photo = st.file_uploader(
        "📷 Загрузить фотографию задания",
        type=["png", "jpg", "jpeg", "webp"],
        key=f"uploader_{st.session_state.uploader_key}",
    )
    if photo:
        st.image(photo, caption="Фото будет отправлено вместе с вопросом", width=260)
        if st.button("🔍 Решить задание с фото", type="primary"):
            st.session_state.pending = "Реши это задание по шагам."

    cols = st.columns(3)
    for i, (label, prompt) in enumerate(QUICK_TOPICS.items()):
        if cols[i % 3].button(label, use_container_width=True, key=f"topic_{i}"):
            st.session_state.pending = prompt

    # История чата
    for m in st.session_state.messages:
        with st.chat_message("user" if m["role"] == "user" else "assistant"):
            if m.get("image"):
                st.image(m["image"], width=240)
            st.markdown(m["text"])

    typed = st.chat_input("Напиши вопрос...")
    user_text = typed or st.session_state.pending
    st.session_state.pending = None

    if user_text and client:
        msg = {"role": "user", "text": user_text}
        if photo:
            msg["image"] = photo.getvalue()
            msg["mime"] = photo.type or "image/jpeg"
        st.session_state.messages.append(msg)

        with st.chat_message("user"):
            if msg.get("image"):
                st.image(msg["image"], width=240)
            st.markdown(user_text)

        with st.chat_message("assistant"):
            answer = st.write_stream(
                stream_answer(client, st.session_state.messages, build_system_prompt(lang, style))
            )
        st.session_state.messages.append({"role": "model", "text": answer})

        if photo:  # сбросить загрузчик после отправки
            st.session_state.uploader_key += 1
            st.rerun()

# ============================ ВКЛАДКА: ТЕСТЫ ============================
def generate_ai_questions(topic, n):
    prompt = f"""Составь {n} новых тестовых вопросов уровня ОРТ (Кыргызстан) по теме «{topic}».
Верни ТОЛЬКО JSON-массив объектов вида:
{{"topic": "{topic}", "q": "текст вопроса", "options": ["A","B","C","D"], "answer": 0, "explain": "краткое решение"}}
Требования: ровно 4 варианта, answer — индекс верного (0-3), только один верный ответ,
формулы в LaTeX через $...$, ответ обязательно проверь расчётом."""
    raw = ask_once(client, prompt, json_mode=True)
    data = json.loads(raw)
    result = []
    for d in data:
        if (
            isinstance(d.get("options"), list)
            and len(d["options"]) == 4
            and isinstance(d.get("answer"), int)
            and 0 <= d["answer"] < 4
        ):
            result.append(
                {"topic": topic, "q": d["q"], "options": d["options"], "answer": d["answer"], "explain": d.get("explain", "")}
            )
    return result


with tab_tests:
    st.subheader("Тренировочные тесты")

    c1, c2 = st.columns(2)
    topic_choice = c1.selectbox("Тема", ["Все темы"] + TOPICS)
    count = c2.slider("Количество вопросов", 3, 10, 5)

    b1, b2 = st.columns(2)
    start_bank = b1.button("▶️ Начать тест", use_container_width=True, type="primary")
    start_ai = b2.button("✨ Новые вопросы от ИИ", use_container_width=True, disabled=client is None)

    if start_bank:
        pool = [q for q in QUESTION_BANK if topic_choice in ("Все темы", q["topic"])]
        st.session_state.quiz = random.sample(pool, min(count, len(pool)))
        st.session_state.quiz_submitted = False
        st.session_state.quiz_id += 1
        st.session_state.review = None

    if start_ai:
        topic_for_ai = TOPICS[0] if topic_choice == "Все темы" else topic_choice
        if topic_choice == "Все темы":
            topic_for_ai = random.choice(TOPICS)
        with st.spinner("ИИ составляет вопросы..."):
            try:
                qs = generate_ai_questions(topic_for_ai, count)
                if qs:
                    st.session_state.quiz = qs
                    st.session_state.quiz_submitted = False
                    st.session_state.quiz_id += 1
                    st.session_state.review = None
                else:
                    st.warning("ИИ вернул неверный формат. Попробуй ещё раз.")
            except Exception as e:  # noqa: BLE001
                st.error(f"Не удалось создать вопросы: {e}")

    quiz = st.session_state.quiz
    if quiz:
        qid = st.session_state.quiz_id
        if not st.session_state.quiz_submitted:
            with st.form(f"quiz_form_{qid}"):
                for i, q in enumerate(quiz):
                    st.markdown(f"**{i + 1}. {q['q']}**  \n:gray[{q['topic']}]")
                    st.radio(
                        "Ответ",
                        range(4),
                        index=None,
                        format_func=lambda j, q=q: f"{'ABCD'[j]}) {q['options'][j]}",
                        key=f"ans_{qid}_{i}",
                        label_visibility="collapsed",
                    )
                    st.write("")
                submitted = st.form_submit_button("✅ Проверить ответы", type="primary")
            if submitted:
                st.session_state.quiz_answers = {i: st.session_state.get(f"ans_{qid}_{i}") for i in range(len(quiz))}
                for i, q in enumerate(quiz):
                    stat = st.session_state.stats.setdefault(q["topic"], [0, 0])
                    stat[1] += 1
                    if st.session_state.quiz_answers[i] == q["answer"]:
                        stat[0] += 1
                st.session_state.quiz_submitted = True
                st.rerun()
        else:
            answers = st.session_state.quiz_answers
            correct = sum(1 for i, q in enumerate(quiz) if answers.get(i) == q["answer"])
            pct = round(100 * correct / len(quiz))
            st.success(f"Результат: **{correct} из {len(quiz)}** ({pct}%)")
            if pct == 100:
                st.balloons()

            wrong = []
            for i, q in enumerate(quiz):
                user_ans = answers.get(i)
                ok = user_ans == q["answer"]
                with st.expander(f"{'✅' if ok else '❌'} Вопрос {i + 1}: {q['topic']}", expanded=not ok):
                    st.markdown(q["q"])
                    st.markdown(
                        f"Твой ответ: {('ABCD'[user_ans] + ') ' + q['options'][user_ans]) if user_ans is not None else '—'}"
                    )
                    st.markdown(f"Правильный: **{'ABCD'[q['answer']]}) {q['options'][q['answer']]}**")
                    st.info(q["explain"])
                if not ok:
                    wrong.append(q)

            if wrong and client:
                if st.button("🤖 Разобрать мои ошибки с ИИ"):
                    with st.spinner("Репетитор анализирует ошибки..."):
                        text = "\n".join(
                            f"- {q['q']} (верный ответ: {q['options'][q['answer']]})" for q in wrong
                        )
                        try:
                            st.session_state.review = ask_once(
                                client,
                                "Ученик ошибся в этих заданиях ОРТ. Объясни каждую ошибку простыми словами, "
                                "назови тему, которую стоит повторить, и дай совет:\n" + text,
                                system=build_system_prompt(lang, style),
                            )
                        except Exception as e:  # noqa: BLE001
                            st.error(f"ИИ недоступен: {e}")
            if st.session_state.review:
                st.markdown("### 🤖 Разбор ошибок")
                st.markdown(st.session_state.review)

            if st.button("🔄 Пройти заново"):
                st.session_state.quiz = []
                st.session_state.quiz_submitted = False
                st.rerun()

st.divider()
st.caption("ORT AI — учебный помощник для подготовки к Общереспубликанскому тестированию. ИИ может ошибаться — проверяй важные ответы.")
