import sys
from flask import Flask, render_template_string
from jinja2 import Environment, FileSystemLoader

app = Flask(__name__, template_folder='templates')
app.config['SECRET_KEY'] = 'test'

with app.app_context():
    try:
        from flask import render_template
        res = render_template('chat.html', 
            match_id=1, 
            other_user={'name': 'Alice'}, 
            messages=[{'sender_id': 1, 'message': 'hi'}], 
            current_user_id=1, 
            other_user_id=2)
        print("Success! output len:", len(res))
    except Exception as e:
        import traceback
        traceback.print_exc()
