import os
from flask import Flask, session, redirect, flash, url_for, render_template, request, jsonify, Blueprint
from flask_login import LoginManager, login_required, current_user, login_user, logout_user
# from flask_sqlalchemy import SQLAlchemy
from flask_wtf.csrf import CSRFProtect
from dotenv import load_dotenv
from flask_migrate import Migrate
from datetime import datetime, timedelta
from data_models import Event
from event_logger import log_lesson, log_review

load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), '.env'))

from extensions import db
import secrets
import json
from datetime import timedelta, datetime
from utils import calculate_next_review, update_streak, time_ago
import random

basedir = os.path.abspath(os.path.dirname(__file__))
os.environ['ADMIN_PASSWORD'] = 'admin123'

app = Flask(__name__)

# Конфигурация: внешняя БД задаётся через DATABASE_URL.
# Если переменная не задана, используется SQLite для локальной разработки.
database_url = os.getenv('DATABASE_URL') or os.getenv('SQLALCHEMY_DATABASE_URI')
if database_url and database_url.startswith('postgres://'):
    database_url = database_url.replace('postgres://', 'postgresql://', 1)
app.config['SQLALCHEMY_DATABASE_URI'] = database_url or ('sqlite:///' + os.path.join(basedir, 'wordquest.db'))
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['SQLALCHEMY_ENGINE_OPTIONS'] = {'pool_pre_ping': True}
app.config['SECRET_KEY'] = os.getenv('SECRET_KEY') or 'dev-only-change-this-secret-before-deploy'

csrf = CSRFProtect(app)

db.init_app(app)
migrate = Migrate(app, db)
# Инициализация Flask-Login
login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login'  # куда перенаправлять неавторизованных
login_manager.login_message = 'Пожалуйста, войдите, чтобы получить доступ.'
login_manager.login_view = 'auth.login'


from data_models import User, Test, Question, Word, UserWord, UserTestProgress
from auth import auth as auth_blueprint
from api import api as api_blueprint

app.register_blueprint(auth_blueprint, url_prefix='/')
app.register_blueprint(api_blueprint, url_prefix='/api/admin')

@app.route('/')
def hello():
    return redirect('/dashboard')

@app.route('/tests_debug')
def list_tests():
    tests = Test.query.all()
    result = []
    for t in tests:
        result.append({
            'id': t.id,
            'title': t.title,
            'words': [w.english for w in t.words]
        })
    return {'tests': result}

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

@app.route('/dashboard')
@login_required
def dashboard():
    return render_template('dashboard.html')

@app.route('/tests')
@login_required
def tests_catalog():
    return redirect('/challenges')
    
@app.route('/wordbag')
@login_required
def wordbag():
    user_words = UserWord.query.filter_by(user_id=current_user.id).all()
    # Подготовим данные для отображения: слово, перевод, ранг, last_review в виде "X часов назад"
    words_data = []
    now = datetime.utcnow()
    for uw in user_words:
        time_diff = now - uw.last_review
        hours_ago = time_diff.total_seconds() / 3600
        if hours_ago < 1:
            ago_str = "меньше часа назад"
        elif hours_ago < 24:
            ago_str = f"{int(hours_ago)} ч. назад"
        else:
            days_ago = int(hours_ago / 24)
            ago_str = f"{days_ago} дн. назад"

        word_data = db.session.get(Word, uw.word_id)
        # Получаем информацию про само слово
        
        words_data.append({
            'word': word_data.english,
            'translation': word_data.russian,
            'rank': uw.rank,
            'last_review': ago_str,
            'need_review': uw.next_review <= now  # пора повторять?
        })
    # Есть ли слова, доступные для повторения?
    has_due = any(w['need_review'] for w in words_data)
    return render_template('wordbag.html', words=words_data, has_due=has_due)

@app.route('/stats')
@login_required
def stats():
    completed_tests = UserTestProgress.query.filter_by(user_id=current_user.id, completed=True).count()
    words_count = UserWord.query.filter_by(user_id=current_user.id).count()
    return render_template('stats.html',
                           streak=current_user.streak,
                           max_streak=current_user.max_streak,
                           completed_tests=completed_tests,
                           words_count=words_count)

@app.route('/challenges')
@login_required
def challenges():
    tests = Test.query.order_by(Test.level, Test.order).all()
    completed_set = {t.test_id for t in UserTestProgress.query.filter_by(user_id=current_user.id, completed=True).all()}
    completed_order_set = set()
    for test_id in completed_set:
        completed_test = Test.query.filter_by(id=test_id).one_or_none()
        if completed_test:
            completed_order_set.add(completed_test.order)
    print(completed_order_set)
    # Определим доступность: если order==1, или (order-1) есть в completed_set
    accessible = []
    for t in tests:
        if t.order == 1 or (t.order - 1) in completed_order_set:
            accessible.append(t.id)
    return render_template('challenges.html', tests=tests,
                           completed=completed_order_set,
                           accessible=accessible)

@app.route('/test/<int:test_id>')
@login_required
def take_test(test_id):
    test = Test.query.get_or_404(test_id)
    # Проверим доступность: либо первый тест в уровне, либо предыдущий пройден.
    # Эта логика будет использоваться и при старте, и при ответах.
    return render_template('test.html', test=test)

@app.route('/test/<int:test_id>/question/<int:question_index>')
@login_required
def get_question(test_id, question_index):
    test = Test.query.get_or_404(test_id)
    questions = Question.query.filter_by(test_id=test_id).order_by(Question.id).all()
    if question_index >= len(questions):
        return jsonify({'finished': True, 'score': ..., 'total': len(questions), 'new_words': [...]})
    q = questions[question_index]
    content = json.loads(q.content)  # предполагаем, что content – это JSON с 'options' и 'prompt'
    print('[DEBUG]', content)
    return jsonify({
        'index': question_index,
        'prompt': content.get('prompt', 'Выберите перевод'),
        'options': content.get('options', []),
        'total': len(questions)
    })

@app.route('/test/<int:test_id>/answer', methods=['POST'])
@login_required
def answer_question(test_id):
    data = request.get_json()
    question_index = data['question_index']
    user_answer = data['answer']
    test = Test.query.get_or_404(test_id)
    questions = Question.query.filter_by(test_id=test_id).order_by(Question.id).all()
    q = questions[question_index]
    correct = (user_answer.strip().lower() == q.correct_answer.strip().lower())

    # Сохраняем прогресс: можно хранить временные данные в сессии или создать таблицу для ответов.
    # Для MVP будем хранить прогресс в сессии Flask.
    if 'test_progress' not in session:
        session['test_progress'] = { 'correct': 0, 'answers': [] }
    progress = session['test_progress']
    if correct:
        progress['correct'] += 1
    progress['answers'].append({'qid': q.id, 'correct': correct})

    # Если это последний вопрос – завершаем тест
    if question_index + 1 >= len(questions):
        # Отмечаем тест как пройденный
        progress_record = UserTestProgress.query.filter_by(user_id=current_user.id, test_id=test_id).first()
        if not progress_record:
            progress_record = UserTestProgress(user_id=current_user.id, test_id=test_id)
            db.session.add(progress_record)
        progress_record.completed = True
        # Добавляем слова пользователю (из связи test.words)
        new_words = []
        now = datetime.now()
        for word in test.words:
            # Проверяем, нет ли уже записи (чтобы не дублировать)
            existing = UserWord.query.filter_by(user_id=current_user.id, word_id=word.id).first()
            if not existing:
                new_word = UserWord(user_id=current_user.id, word_id=word.id,
                                    rank=0, last_review=now,
                                    next_review=now + timedelta(hours=12))
                db.session.add(new_word)
                new_words.append(word.english)
                
                db.session.commit()  # сохранение прогресса теста и слов
                update_streak(current_user)
                db.session.commit()
        log_lesson(
                current_user.email,
                lesson_id=test_id,
                lesson_title=test.title,
                new_words=new_words,
                reviewed_words=[],
                correct=correct,
                total=len(questions),
                duration_sec=str(len(questions) * 5) + " sec"
            )
        db.session.commit()
        # Очищаем прогресс в сессии
        session.pop('test_progress', None)
        return jsonify({'correct': correct, 'next_question': None, 'finished': True,
                        'score': progress['correct'], 'total': len(questions),
                        'new_words': new_words})
    else:
        session['test_progress'] = progress
        next_idx = question_index + 1
        return jsonify({'correct': correct, 'next_question': next_idx, 'finished': False})
        

@app.route('/training')
@login_required
def training():
    now = datetime.utcnow()
    due_words = UserWord.query.filter_by(user_id=current_user.id).filter(UserWord.next_review <= now).limit(20).all()
    if not due_words:
        flash('Нет слов для повторения.')
        return redirect(url_for('wordbag'))
    # Перемешиваем и сохраняем ID
    random.shuffle(due_words)
    session['training_words'] = [uw.id for uw in due_words]
    session['training_index'] = 0
    session['training_correct'] = 0
    first_uw = due_words[0]
    first_word = db.session.get(Word, first_uw.word_id)
    return render_template('training.html', first_word=first_uw, russian=first_word.russian)

@app.route('/process_training', methods=['POST'])
@login_required
def process_training():
    if 'training_words' not in session:
        return jsonify({'error': 'Сессия тренировки не найдена'}), 400
    word_ids = session['training_words']
    current_index = session['training_index']
    if current_index >= len(word_ids):
        return jsonify({'finished': True})  # на всякий случай

    data = request.get_json()
    user_answer = data.get('answer', '').strip().lower()

    uw_id = word_ids[current_index]
    user_word = UserWord.query.get(uw_id)
    word = db.session.get(Word, user_word.word_id) 
    correct_answer = word.english.lower()
    is_correct = (user_answer == correct_answer)

    # Вычисляем время с последнего повторения
    now = datetime.utcnow()
    time_since = (now - user_word.last_review).total_seconds() / 3600.0
    new_rank, new_interval = calculate_next_review(user_word.rank, is_correct, time_since)

    # Обновляем запись
    user_word.rank = new_rank
    user_word.last_review = now
    user_word.next_review = now + timedelta(hours=new_interval)
    user_word.times_reviewed += 1
    db.session.commit()

    if is_correct:
        session['training_correct'] += 1

    # Переходим к следующему слову
    session['training_index'] = current_index + 1
    next_index = session['training_index']
    if next_index >= len(word_ids):
        # Завершение тренировки
        score = session['training_correct']
        total = len(word_ids)
        # Обновление стрика
        update_streak(current_user)
        # Очистка сессии
        session.pop('training_words', None)
        session.pop('training_index', None)
        session.pop('training_correct', None)
        
        update_streak(current_user)
        db.session.commit()

        reviewed_words = [db.session.get(UserWord.query.get(wid)).english.lower() for wid in word_ids]

        log_review(
            current_user.email,
            session_id='bag_of_words',
            new_words=[],
            reviewed_words=reviewed_words,
            correct=score,
            total=total,
            duration_sec=str(len(reviewed_words)*5) + " sec"
        )
        db.session.commit()
        
        return jsonify({
            'finished': True,
            'score': score,
            'total': total,
            'streak': current_user.streak,
            'message': f'Вы ответили правильно на {score} из {total}. Стрик: {current_user.streak} дн.'
        })
    else:
        user_word = UserWord.query.get(word_ids[next_index])
        next_word = db.session.get(Word, user_word.word_id)
        return jsonify({
            'finished': False,
            'correct': is_correct,
            'next_word': {
                'russian': next_word.russian,
                'id': user_word.id
            }
        })

@app.route('/admin')
def admin_panel():
    return render_template('admin_panel.html')

if __name__ == '__main__':
    app.run(debug=True)
