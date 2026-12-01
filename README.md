# Midi Medical Chatbot

Midi Medical Chatbot (Midi for short) is a symptom-check chatbot. You tell Midi how you feel, answer a few yes-or-no questions, and Midi shows which conditions match best, how serious it looks, and what to do next.

**Owner and maintainer:** benyakhou22. Midi's design, engine, features and roadmap are mine.

> Midi gives an estimate from a small public dataset. It is not a medical diagnosis. If you feel very unwell, call a doctor or emergency services.

## What Midi does

- **Several symptoms at once.** Search as you type, add as many symptoms as you have, and remove any you added by mistake.
- **Smart questions.** Midi picks the question that tells it the most each time, so most checks are done in 3 to 6 questions. You can answer *Yes*, *No* or *Not sure*.
- **Live likelihood chart.** While you answer, the side panel shows the three most likely conditions and how sure Midi is about each.
- **Severity thermometer.** The thermometer rises with each symptom you confirm and how long you've had it. Above 13, Midi recommends seeing a doctor.
- **Urgent-symptom alerts.** Symptoms such as chest pain, breathlessness, slurred speech or weakness on one side trigger an immediate "call emergency services" warning.
- **Clear result.** The most likely conditions with a match percentage, a short description and the steps to take.
- **Save as PDF.** Print or save the result to show a doctor.
- **Recent checks.** Midi remembers your last checks in your browser (nothing is sent anywhere) and lists them on the welcome screen.
- **Voice input.** Speak your answers in browsers that support it (Chrome, Edge).
- **Works on phones**, supports dark mode and keyboard use, and respects reduced motion.

## How the engine works

Midi's engine (`engine.py`) is a Bayesian interview:

1. A Bernoulli naive Bayes model learns, for each of the 41 conditions, how likely each of the 132 symptoms is.
2. Every answer is *yes*, *no* or *not asked / not sure*. Only real answers change the probabilities, so a question Midi never asked doesn't count against a condition.
3. The next question is the symptom with the highest **expected information gain**: the answer that is expected to narrow the list down the most.
4. Midi stops when one condition reaches 90% or after 12 questions.

Results on the bundled data:

| Check | Result |
| --- | --- |
| Full symptom lists from `Data/Testing.csv` | 41 of 41 correct |
| Simulated patients, one per condition | 41 of 41 correct, 3 questions on average, 6 at most |

The API is stateless. The browser sends all answers each time:

| Route | Does |
| --- | --- |
| `GET /api/symptoms?q=…&exclude=…` | Search symptoms |
| `POST /api/next` | Current ranking, severity, urgent symptoms and the next question |
| `POST /api/result` | Final result with descriptions and steps to take |

## Run Midi Medical Chatbot

Requires Python 3.10 or newer.

```bash
pip install -r requirements.txt
python app.py
```

Then open http://127.0.0.1:5000.

## Run the tests

Engine tests:

```bash
python -m unittest tests.test_engine -v
```

Browser tests with Playwright (they start Midi themselves and drive a real Chromium):

```bash
pip install playwright
python -m playwright install chromium
python -m unittest tests.test_e2e -v
```

## Project layout

```
app.py              Web server and API
engine.py           Midi's engine (Bayesian interview)
templates/          The page
static/             Styles and browser code
tests/              Engine and browser tests
Data/, MasterData/  Symptom and condition data
legacy/chat_bot.py  The original terminal bot (needs pyttsx3), kept for reference
```

## Roadmap

- More languages
- A larger, newer medical dataset
- Booking an appointment from the result

## Acknowledgements

Midi started from the open-source *healthcare-chatbot* project on GitHub, a terminal chatbot built with scikit-learn, whose author invited others to take it further. Midi replaces its core with a new engine and adds a web interface and the features listed above. The symptom and condition data comes from that project.
