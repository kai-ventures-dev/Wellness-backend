from flask import Flask, send_from_directory
from flask_cors import CORS
from app.api.routes.routes_m import routes_blueprint
from app.api.routes.health_tracking import health_blueprint
from app.api.routes.questions_generator import questions_blueprint
from app.api.routes.auth_routes import auth_blueprint
from app.api.routes.chat_routes import chat_blueprint

# Create Flask app
app = Flask(__name__)

# Configure CORS
CORS(app, resources={r"/*": {"origins": "*"}})

# Mount static files
app.static_folder = 'app/static'

# Register blueprints
app.register_blueprint(routes_blueprint, url_prefix='/api')
app.register_blueprint(health_blueprint, url_prefix='/api/health')
app.register_blueprint(questions_blueprint, url_prefix='/api/questions')
app.register_blueprint(auth_blueprint, url_prefix='/api/auth')
app.register_blueprint(chat_blueprint, url_prefix='/api/chat')

# Serve index.html at root
@app.route('/')
def read_index():
    return send_from_directory('app/static', 'index.html')

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8080, debug=True)

