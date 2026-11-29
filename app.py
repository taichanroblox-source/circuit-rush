from flask import Flask
app = Flask(__name__)

@app.get('/')
def home():
    return app.send_static_file('index.html')

@app.get('/health')
def health():
    return {'ok': True}
