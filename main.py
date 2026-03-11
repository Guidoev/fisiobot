import logging
import json
import random
import time
import requests
import os
from dotenv import load_dotenv


import telegram
import telegram._bot
from telegram import ReplyKeyboardMarkup, ReplyKeyboardRemove, Update
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
    ConversationHandler,
    MessageHandler,
    filters,
)

#-----------------------------------------------------------------------------------------------------------------------
#user_data:
# - db:                 list of questions, selected by type
# - question_type:      type of questions (0: items, 1: all, 2+: other types)
# - scope               focus of the question in item type (author|item|year)
# - total:              total number of questions loaded (len(db))
# - choice:             selected mode [ENDLESS/SIMULATION]
# - done:               number of questions answered
# - correct:            number of correct answers
# - qty:                selected number of questions if mode = Simulation
# - sequence:           random sequence of integers selecting the question order

#-----------------------------------------------------------------------------------------------------------------------

class Question:
    def __init__(self, type, question, correct_answer, options:list, img:None):
        self.type=type
        self.question=question
        self.correct_answer=correct_answer
        self.options=options
        self.options.append(correct_answer)
        self.img=img


def loadQuestions(user_data):

    questions = []

    if user_data['question_type'] <= 1:
        with open('item_db.json', 'r', encoding="utf-8") as file:
            data = json.load(file)
            for item in data:
                if user_data['scope'] == 0: # 0: autore, 1: nome, 2: anno
                    questions.append(Question(0, f"Chi è l'autore dell'opera {item['item']} ({item['year']})?", item['author'], item['author_options'], item['image_url']))
                elif user_data['scope'] == 1:
                    questions.append(Question(0, f"Come si chiama l'opera raffigurata, progettata da {item['author']} ({item['year']})?", item['item'], item['item_options'], item['image_url']))
                else:
                    #TODO ADD YEAR - replicated line above
                    questions.append(Question(0, f"Come si chiama l'opera raffigurata, progettata da {item['author']} ({item['year']})?", item['item'], item['item_options'], item['image_url']))

    if user_data['question_type'] >= 1:
        with open('question_db.json', 'r', encoding="utf-8") as file:
            data = json.load(file)
            for item in data:
                if user_data['question_type'] == 1 or user_data['question_type'] == item['type']:
                    questions.append(Question(item['type'], item['question'], item['answer'], item['options'], item.get('image_url', None)))

    user_data['db'] = questions
    user_data['total'] = len(questions)
    user_data['sequence'] = [_ for _ in range(user_data['total'])]
    random.shuffle(user_data['sequence'])

    return

async def print_question(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_data = context.user_data

    question = user_data['db'][user_data['sequence'][user_data['done']%user_data['total']]]

    random.shuffle(question.options)

    question_keyboard = [[question.options[0], question.options[1]],[question.options[2],question.options[3]],["Interrompi"]]
    markupQ = ReplyKeyboardMarkup(question_keyboard)

    text = f"<b>• Domanda {user_data['done'] + 1}" + ("/{} - ({:.2f}%)".format(user_data['qty'], (user_data['done'] + 1) / float(user_data['qty']) * 100) if 'qty' in user_data.keys() else '') + "</b>\n" + question.question

    if question.img:
        await update.message.reply_photo(question.img, caption=text, parse_mode=telegram.constants.ParseMode.HTML, reply_markup=markupQ)
    else:
        await update.message.reply_text(text,parse_mode=telegram.constants.ParseMode.HTML, reply_markup=markupQ)


#-----------------------------------------------------------------------------------------------------------------------

# Enable logging
logging.basicConfig(format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.INFO)

# set higher logging level for httpx to avoid all GET and POST requests being logged
logging.getLogger("httpx").setLevel(logging.WARNING)
logger = logging.getLogger(__name__)

#-----------------------------------------------------------------------------------------------------------------------

CHOOSING, TYPE, SCOPE, AMOUNT, QUESTIONS = range(5)

start_keyboard = [["/start"]]
markupS = ReplyKeyboardMarkup(start_keyboard)

type_keyboard = [["Storia del Progetto", "Cultura Tecnologica", "Miste"], ["Termina"]]
markupT = ReplyKeyboardMarkup(type_keyboard)

scope_keyboard = [["Autore", "Nome Oggetto", "Anno"], ["Termina"]]
markupH = ReplyKeyboardMarkup(scope_keyboard)

menu_keyboard = [["Simulation", "Endless"], ["Termina"]]
markupM = ReplyKeyboardMarkup(menu_keyboard)

qty_keyboard = [["15", "25", "35"],["45", "60", "100"]]
markupN = ReplyKeyboardMarkup(qty_keyboard)

question_keyboard = [["Interrompi"]]
markupQ = ReplyKeyboardMarkup(question_keyboard)

#-----------------------------------------------------------------------------------------------------------------------
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:

    await update.message.reply_text("Ciao Narcys, sei pronto a sfondare sto esame?", parse_mode=telegram.constants.ParseMode.HTML)
    await update.message.reply_text("Seleziona l'argomento:", parse_mode=telegram.constants.ParseMode.HTML, reply_markup=markupT)
    return TYPE

async def type_choice(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    user_data = context.user_data
    if update.message.text == "Storia del Progetto":
        user_data['question_type'] = 0
    elif update.message.text == "Cultura Tecnologica":
        user_data['question_type'] = 2
    else:
        user_data['question_type'] = 1

    if user_data['question_type'] <= 1:
        await update.message.reply_text("Su che caratteristica degli oggetti di design vuoi misurarti?", parse_mode=telegram.constants.ParseMode.HTML,reply_markup=markupH)
        return SCOPE

    await update.message.reply_text("Seleziona il tipo di prova:", parse_mode=telegram.constants.ParseMode.HTML, reply_markup=markupM)
    return CHOOSING

async def scope_choice(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    user_data = context.user_data
    if update.message.text == "Anno":
        user_data['scope'] = 2
    elif update.message.text == "Autore":
        user_data['scope'] = 0
    else:
        user_data['scope'] = 1
    await update.message.reply_text("Seleziona il tipo di prova:", parse_mode=telegram.constants.ParseMode.HTML, reply_markup=markupM)
    return CHOOSING


async def regular_choice(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    user_data = context.user_data

    loadQuestions(user_data)

    user_data["choice"] = update.message.text

    user_data["done"] = 0
    user_data["correct"] = 0

    if user_data["choice"] == "Endless":

        await update.message.reply_text("<b>Inizio Modalità Endless</b>\n\n<code>---------------------------------</code>", parse_mode=telegram.constants.ParseMode.HTML)
        await print_question(update, context)

        return QUESTIONS
    else:
        await update.message.reply_text("Quante Domande?", parse_mode=telegram.constants.ParseMode.HTML, reply_markup=markupN)
        return AMOUNT

async def question_choice(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    user_data = context.user_data

    user_data["qty"] = update.message.text

    await update.message.reply_text(f"<b>Inizio Simulazione ({user_data['qty']} Domande)</b>\n\n<code>---------------------------------</code>", parse_mode=telegram.constants.ParseMode.HTML)
    await print_question(update, context)

    return QUESTIONS


async def main_loop(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    user_data = context.user_data

    question = user_data['db'][user_data['sequence'][user_data['done'] % user_data['total']]]

    answer = update.message.text

    if answer == "Interrompi":
        if user_data['choice'] == "Endless":
            await update.message.reply_text(f"\n\n<code>------------- report ------------\nDomande fatte: {user_data['done']}\nRisposte Corrette: {user_data['correct']}\nPercentuale di successo: {'{:.2f}'.format(user_data['correct'] / float(user_data['done'])*100)}%\n---------------------------------</code>\n", parse_mode=telegram.constants.ParseMode.HTML)

        user_data.clear()

        await update.message.reply_text("Seleziona l'argomento:", parse_mode=telegram.constants.ParseMode.HTML, reply_markup=markupT)
        return TYPE

    if question.correct_answer == answer:
        text = u'----------✅' + "<b>CORRETTO!!</b>" + u'✅----------'
        user_data["correct"] += 1
    else:
        text = u'----------❌' + "<b>SBAGLIATO</b>" + u'❌----------' + f"\n[{question.correct_answer}]"

    user_data["done"] += 1

    if user_data["choice"] == "Simulation":
        if user_data["done"] >= int(user_data["qty"]):
            text += f"\n\n<code>------------- report ------------\nDomande fatte: {user_data['done']}\nRisposte Corrette: {user_data['correct']}\nPercentuale di successo: {'{:.2f}'.format(user_data['correct']/float(user_data['done'])*100)}%\n---------------------------------</code>\n\nSeleziona l'argomento:"
            user_data.clear()
            await update.message.reply_text(text, parse_mode=telegram.constants.ParseMode.HTML, reply_markup=markupT)
            return TYPE
    else:
        text += f"\n\n<code>--------- partial report --------\nDomande fatte: {user_data['done']}\nRisposte Corrette: {user_data['correct']}\nPercentuale di successo: {'{:.2f}'.format(user_data['correct'] / float(user_data['done'])*100)}%\n---------------------------------</code>\n"
        if user_data["done"] >= user_data['total']:
            random.shuffle(user_data["sequence"])

    await update.message.reply_text(text, parse_mode=telegram.constants.ParseMode.HTML)

    time.sleep(700 / 1000)

    await print_question(update, context)

    return QUESTIONS

#-----------------------------------------------------------------------------------------------------------------------

async def done(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if update.message.text != "Termina":
        await update.message.reply_text("Input Errato")
    user_data = context.user_data
    user_data.clear()

    await update.message.reply_text("Termino DesignBot", reply_markup=markupS)

    return ConversationHandler.END



def main() -> None:

    load_dotenv()

    api_key = os.getenv('API_KEY')

    application = Application.builder().token(api_key).build()


    conv_handler = ConversationHandler(
        entry_points=[CommandHandler("start", start)],

        states={
            CHOOSING: [
                MessageHandler(filters.Regex("^(Simulation|Endless)$"), regular_choice)
            ],
            TYPE: [
                MessageHandler(filters.Regex("^(Storia del Progetto|Cultura Tecnologica)$"), type_choice)
            ],
            SCOPE: [
                MessageHandler(filters.Regex("^(Autore|Nome Oggetto|Anno)$"), scope_choice)
            ],
            AMOUNT: [
                MessageHandler(filters.Regex("^(15|25|35|40|60|100)$"), question_choice)
            ],
            QUESTIONS: [
                MessageHandler(None, main_loop)
            ],
        },
        fallbacks=[MessageHandler(None, done)],
    )

    application.add_handler(conv_handler)

    application.run_polling(allowed_updates=Update.ALL_TYPES)



if __name__ == "__main__":
    main()