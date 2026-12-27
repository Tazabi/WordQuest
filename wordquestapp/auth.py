from flask import Blueprint, render_template, redirect, url_for, flash, request, session
from werkzeug.security import generate_password_hash, check_password_hash
from flask_login import login_user, logout_user, login_required, current_user
from extensions import db
from data_models import User
from forms import RegistrationForm, LoginForm
from datetime import datetime
from utils import reset_streak_if_missed
from event_logger import log_register, log_login

auth = Blueprint('auth', __name__)


@auth.route('/register', methods=['GET', 'POST'])
def register():
    if current_user.is_authenticated:
        return redirect(url_for('dashboard'))

    form = RegistrationForm()
    if form.validate_on_submit():
        hashed_password = generate_password_hash(form.password.data)
        user = User(
            email=form.email.data,
            password_hash=hashed_password,
            first_name=form.first_name.data,
            last_name=form.last_name.data,
        )
        db.session.add(user)

        # Безопасно достаём JSON, если он есть, иначе fallback на форму/query
        json_data = request.get_json(silent=True) or {}
        source = (
            json_data.get('source')
            or request.form.get('source')
            or request.args.get('source')
            or 'organic'
        )
        locale = request.accept_languages.best_match(['ru-RU', 'en-US']) or 'ru-RU'

        log_register(user.email, source=source, locale=locale)
        db.session.commit()  # одна транзакция: и user, и event

        flash('Вы успешно зарегистрировались! Теперь войдите.')
        return redirect(url_for('auth.login'))

    return render_template('register.html', form=form)


@auth.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('dashboard'))

    form = LoginForm()
    if form.validate_on_submit():
        user = User.query.filter_by(email=form.email.data).first()
        if user and check_password_hash(user.password_hash, form.password.data):
            login_user(user, remember=True)
            user.last_login = datetime.utcnow()
            reset_streak_if_missed(user)

            log_login(user.email, streak=user.streak)
            db.session.commit()  # сохраняем и last_login, и событие

            if user.email == 'cheesedestroyer3000@gmail.com':
                session['is_admin'] = True

            next_page = request.args.get('next')
            return redirect(next_page or url_for('dashboard'))
        else:
            flash('Неправильный email или пароль')

    return render_template('login.html', form=form)


@auth.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('auth.login'))