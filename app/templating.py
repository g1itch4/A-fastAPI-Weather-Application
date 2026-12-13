"""Shared Jinja2 template engine.

Jinja2 turns an HTML file with placeholders ({{ value }}) and logic
({% for %}, {% if %}) into final HTML on the server.
Docs: https://fastapi.tiangolo.com/advanced/templates/

SECURITY: Jinja2Templates enables *autoescaping* for .html files: characters
like < > & " ' in inserted values become harmless entities (&lt; ...). This is
what prevents XSS when we show user-supplied text (e.g. the city they typed).
Never use the `|safe` filter on user input.
"""

from pathlib import Path

from fastapi.templating import Jinja2Templates
from jinja2 import pass_context

# Path(__file__) is THIS file; .parent is the app/ folder. Building paths from
# it works no matter which directory the server is started from.
BASE_DIR = Path(__file__).resolve().parent

templates = Jinja2Templates(directory=BASE_DIR / "templates")


@pass_context
def relative_url_for(context, name: str, /, **path_params) -> str:
    """Template `url_for` that returns RELATIVE paths such as "/forecast".

    Starlette's built-in url_for returns ABSOLUTE URLs ("http://host/forecast")
    built from the scheme the server *sees*. Behind a TLS-terminating proxy
    (Render, Nginx) the server sees plain http, so the page would link to
    http://... assets from an https page; browsers block that as mixed content
    and the CSS silently fails to load. A relative path always inherits the
    scheme and host the visitor used, so it works everywhere.
    """
    request = context["request"]
    return str(request.app.url_path_for(name, **path_params))


# Replace the built-in global: templates keep calling url_for(...) unchanged.
templates.env.globals["url_for"] = relative_url_for
