import os
from flask import Flask
from flask_cors import CORS
from dotenv import load_dotenv

# Local Imports
from utils.models import db
from utils.db_utils import init_db
from routes import register_blueprints

def create_app():
    load_dotenv()
    
    app = Flask(__name__, static_folder='static')
    CORS(app)
    
    # Configuration
    sim_db_path = os.path.join(os.path.dirname(__file__), 'data', 'simulations.db')
    app.config['SQLALCHEMY_DATABASE_URI'] = f'sqlite:///{sim_db_path}'
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
    
    # Initialize Extensions
    db.init_app(app)
    
    # Run migrations and setup
    init_db(app, sim_db_path)
    
    # Register Routes via Blueprints
    register_blueprints(app)
    
    return app

if __name__ == '__main__':
    # Flask Dev Mode Disable: Default to debug=False
    # Use FLASK_DEBUG=1 in environment if debug is specifically needed
    debug_mode = os.getenv('FLASK_DEBUG', '0') == '1'
    
    app = create_app()
    app.run(
        host='0.0.0.0', 
        port=5001, 
        debug=debug_mode
    )
