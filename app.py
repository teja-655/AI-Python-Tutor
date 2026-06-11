import os
import json
import random
import traceback
import math
from collections import Counter
from flask import Flask, render_template, request, jsonify, redirect, url_for, flash, session
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash
from flask_login import LoginManager, UserMixin, login_user, login_required, logout_user, current_user
from openai import OpenAI

app = Flask(__name__)
app.secret_key = "super_secret_key_for_demo_v5"

basedir = os.path.abspath(os.path.dirname(__file__))
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///' + os.path.join(basedir, 'tutor_v5.db')
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)
login_manager = LoginManager(app)
login_manager.login_view = 'login'

client = OpenAI(
    api_key="free-key",
    base_url="https://text.pollinations.ai/openai"
)

class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(150), unique=True, nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)
    
    streak_days = db.Column(db.Integer, default=0)
    hours_learned = db.Column(db.Float, default=0.0)
    total_points = db.Column(db.Integer, default=0)
    chart_data = db.Column(db.String, default='[0,0,0,0,0,0,0]') 
    badges = db.Column(db.String, default='[]')
    
    level = db.Column(db.String, nullable=True) 
    syllabus = db.Column(db.Text, nullable=True)
    last_lesson_id = db.Column(db.String, nullable=True)
    course_mode = db.Column(db.String, default="casual") # 'strict' or 'casual'

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

with app.app_context():
    db.create_all()

@app.route('/')
def index():
    if current_user.is_authenticated:
        if current_user.level:
            return redirect(url_for('dashboard'))
        return redirect(url_for('quiz'))
    return redirect(url_for('login'))

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        user = User.query.filter_by(username=username).first()
        if user and check_password_hash(user.password_hash, password):
            login_user(user)
            return redirect(url_for('index'))
        flash('Invalid username or password', 'error')
    return render_template('auth.html')

@app.route('/register', methods=['POST'])
def register():
    username = request.form.get('username')
    password = request.form.get('password')
    if User.query.filter_by(username=username).first():
        flash('Username already exists', 'error')
        return redirect(url_for('login'))
    new_user = User(username=username, password_hash=generate_password_hash(password))
    db.session.add(new_user)
    db.session.commit()
    login_user(new_user)
    flash('Account created successfully!', 'success')
    return redirect(url_for('index'))

@app.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('login'))

@app.route('/quiz')
@login_required
def quiz():
    if current_user.level:
        return redirect(url_for('dashboard'))
        
    try:
        with open('quiz_bank.json', 'r') as f:
            quiz_bank = json.load(f)
    except:
        quiz_bank = []
        
    selected = random.sample(quiz_bank, min(5, len(quiz_bank)))
    
    answer_key = {}
    for q in selected:
        answer_key[q['id']] = {"correct": q['correct'], "reasoning": q['reasoning']}
    session['current_quiz'] = answer_key
    
    return render_template('quiz.html', questions=selected)

@app.route('/api/evaluate_quiz', methods=['POST'])
@login_required
def evaluate_quiz():
    try:
        data = request.get_json(force=True, silent=True) or {}
        answers = data.get('answers', {})
        if not isinstance(answers, dict):
            answers = {}
            
        answer_key = session.get('current_quiz', {})
        
        score = 0
        results = {}
        for q_id, info in answer_key.items():
            user_ans = str(answers.get(q_id, "")).lower()
            correct_ans = str(info["correct"]).lower()
            is_correct = correct_ans in user_ans
            if is_correct:
                score += 1
            results[q_id] = {
                "is_correct": is_correct,
                "reasoning": info["reasoning"]
            }
        
        if score <= 2:
            level = "Beginner"
        elif score <= 4:
            level = "Intermediate"
        else:
            level = "Advanced"

        badges = json.loads(current_user.badges)
        if score == 5 and "Perfect Quiz" not in badges:
            badges.append("Perfect Quiz")
            current_user.badges = json.dumps(badges)

        # Load Static Syllabus
        try:
            with open('comprehensive_syllabus.json', 'r') as f:
                static_syl = json.load(f)
            syllabus_data = static_syl.get(level, {})
        except Exception as e:
            print("Failed to load static syllabus:", e)
            syllabus_data = {}
            
        syllabus_json_str = json.dumps(syllabus_data)
        
        current_user.level = level
        current_user.syllabus = syllabus_json_str
        db.session.commit()

        return jsonify({
            "score": score,
            "level": level,
            "results": results,
            "syllabus": syllabus_data
        })
    except Exception as e:
        tb = traceback.format_exc()
        return jsonify({"score": 0, "level": "Error", "results": {"q_error": {"is_correct": False, "reasoning": f"CRASH: {str(e)} | {tb}"}}, "syllabus": {}})

@app.route('/api/set_mode', methods=['POST'])
@login_required
def set_mode():
    data = request.json or {}
    mode = data.get('mode', 'casual')
    current_user.course_mode = mode
    db.session.commit()
    return jsonify({"success": True})

@app.route('/dashboard', methods=['GET', 'POST'])
@login_required
def dashboard():
    requested_level = request.args.get('track') or current_user.level
    is_locked = False
    
    score_mapping = {"Beginner": 1, "Intermediate": 3, "Advanced": 5}
    actual_score = score_mapping.get(current_user.level, 1)
    req_score = score_mapping.get(requested_level, 1)
    
    if req_score > actual_score:
        is_locked = True
        requested_level = current_user.level

    syllabus_data = {}
    if current_user.syllabus:
        try:
            syllabus_data = json.loads(current_user.syllabus)
        except:
            pass
            
    badges = []
    try:
        badges = json.loads(current_user.badges)
    except:
        pass

    return render_template('dashboard.html', 
                           is_locked=is_locked, 
                           level=requested_level,
                           syllabus=syllabus_data,
                           user=current_user,
                           badges=badges)

@app.route('/api/save_progress', methods=['POST'])
@login_required
def save_progress():
    data = request.json or {}
    lesson_id = data.get('lesson_id')
    if lesson_id:
        current_user.last_lesson_id = lesson_id
        db.session.commit()
    return jsonify({"success": True})

@app.route('/api/reward', methods=['POST'])
@login_required
def reward():
    current_user.total_points += 10
    current_user.hours_learned += 0.05
    try:
        chart_data = json.loads(current_user.chart_data)
        chart_data[-1] += 1
        current_user.chart_data = json.dumps(chart_data)
    except:
        pass
    db.session.commit()
    return jsonify({
        "total_points": current_user.total_points,
        "hours_learned": round(current_user.hours_learned, 1),
        "chart_data": json.loads(current_user.chart_data)
    })

@app.route('/api/reward_challenge', methods=['POST'])
@login_required
def reward_challenge():
    # Reward for passing a Pyodide coding challenge
    current_user.total_points += 50
    current_user.hours_learned += 0.2
    
    badges = []
    try:
        badges = json.loads(current_user.badges)
    except:
        pass
    
    if "Challenge Master" not in badges:
        badges.append("Challenge Master")
        current_user.badges = json.dumps(badges)
        
    db.session.commit()
    return jsonify({"success": True, "total_points": current_user.total_points})

@app.route('/api/leaderboard', methods=['GET'])
@login_required
def leaderboard():
    top_users = User.query.order_by(User.total_points.desc()).limit(10).all()
    results = [{"username": u.username, "points": u.total_points, "level": u.level} for u in top_users]
    return jsonify(results)

def word2vec(text):
    words = text.lower().replace('.', '').replace(',', '').replace('?','').split()
    return Counter(words)

def get_cosine_similarity(vec1, vec2):
    intersection = set(vec1.keys()) & set(vec2.keys())
    numerator = sum([vec1[x] * vec2[x] for x in intersection])
    sum1 = sum([vec1[x]**2 for x in vec1.keys()])
    sum2 = sum([vec2[x]**2 for x in vec2.keys()])
    denominator = math.sqrt(sum1) * math.sqrt(sum2)
    if not denominator: return 0.0
    return float(numerator) / denominator

@app.route('/api/chat', methods=['POST'])
@login_required
def chat():
    data = request.json or {}
    user_msg = data.get('message', '')
    context = data.get('context', '')
    
    # Mathematical Semantic RAG lookup using TF-IDF (Cosine Sim)
    rag_context = ""
    try:
        with open('w3schools_knowledge.json', 'r') as f:
            knowledge = json.load(f)
            
        user_vec = word2vec(user_msg)
        best_score = 0
        best_topic = None
        
        for topic, text in knowledge.items():
            topic_vec = word2vec(topic + " " + text)
            score = get_cosine_similarity(user_vec, topic_vec)
            if score > best_score:
                best_score = score
                best_topic = topic
                
        if best_topic and best_score > 0.05:
            rag_context = f"\n[RAG Semantic Match on {best_topic.upper()}]: {knowledge[best_topic]}"
    except Exception as e:
        print("RAG Error:", e)

    try:
         sys_prompt = f"You are a Socratic Python tutor. You help the user learn by asking guiding questions. Do not just give away the answer. Context of current lesson: {context}."
         if rag_context:
             sys_prompt += f"\nHere is some factual curriculum information you can use to guide them: {rag_context}"
             
         completion = client.chat.completions.create(
            model="openai",
            messages=[
                {"role": "system", "content": sys_prompt},
                {"role": "user", "content": user_msg}
            ]
        )
         reply = completion.choices[0].message.content
    except Exception as e:
         reply = f"API Error: {str(e)}"
    return jsonify({"reply": reply})

if __name__ == '__main__':
    app.run(debug=True, port=5000, host="127.0.0.1")
