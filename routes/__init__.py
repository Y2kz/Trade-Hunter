from .main import main_bp
from .hunt import hunt_bp
from .simulate import simulate_bp
from .wallet import wallet_bp

def register_blueprints(app):
    app.register_blueprint(main_bp)
    app.register_blueprint(hunt_bp, url_prefix='/api')
    app.register_blueprint(simulate_bp, url_prefix='/api/simulate')
    app.register_blueprint(wallet_bp, url_prefix='/api/wallet')
