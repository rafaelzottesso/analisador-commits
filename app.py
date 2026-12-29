"""Aplicação Flask — factory sem banco nem sessões."""

from flask import Flask

from services.formatting import format_number, intensity_level


def create_app() -> Flask:
    app = Flask(__name__)
    app.add_template_filter(format_number, "num")
    app.add_template_filter(intensity_level, "nivel")

    @app.context_processor
    def inject_static_version() -> dict[str, str]:
        return {"static_version": "13"}

    from routes.analyzer import bp

    app.register_blueprint(bp)
    return app


app = create_app()

