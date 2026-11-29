import os
import subprocess
import sys


def application(environ, start_response):
    """
    Temporary WSGI entrypoint for cPanel shared hosting deployment.
    Runs migrations, seeds/refreshes the FC 27 team database, collects static files,
    and creates the subdomain static symlink, printing live status in the browser.
    """
    status = "200 OK"
    headers = [("Content-type", "text/html; charset=utf-8")]
    start_response(status, headers)

    output = [
        "<html><head><title>FIFA Match Creator Deployment Helper</title>",
        "<style>body{font-family:monospace;background:#030712;color:#67e8f9;padding:24px;font-size:14px;line-height:1.5}"
        "h1{color:#ffffff}h3{color:#edb607;margin-top:20px}.success{color:#4ade80;font-weight:bold}"
        ".error{color:#fb7185;font-weight:bold}pre{background:#0f172a;padding:12px;border-radius:8px;overflow:auto}</style></head><body>",
        "<h1>FIFA Match Creator — cPanel Deployment Helper</h1>",
        "<p>Executing deployment tasks. Please wait...</p><hr>",
    ]

    app_dir = os.path.dirname(os.path.abspath(__file__))
    os.chdir(app_dir)
    sys.path.insert(0, app_dir)
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

    python_bin = sys.executable
    output.append(f"<p>Python binary: {python_bin}</p>")
    output.append(f"<p>Working Directory: {app_dir}</p>")

    steps = [
        ("1. Running Migrations", [python_bin, "manage.py", "migrate", "--noinput"]),
        ("2. Seeding / Refreshing EA FC 27 Teams", [python_bin, "manage.py", "seed_teams", "--refresh"]),
        ("3. Collecting Static Files", [python_bin, "manage.py", "collectstatic", "--noinput"]),
    ]

    for title, cmd in steps:
        output.append(f"<h3>{title}:</h3><pre>")
        try:
            res = subprocess.run(cmd, capture_output=True, text=True, check=True)
            output.append(res.stdout or "OK")
            if res.stderr:
                output.append("\n" + res.stderr)
            output.append(f"</pre><p class='success'>✔ {title} completed successfully!</p>")
        except subprocess.CalledProcessError as exc:
            output.append(exc.stdout or "")
            output.append(f"<span class='error'>Error:</span>\n{exc.stderr}")
            output.append("</pre>")

    output.append("<h3>4. Checking Subdomain Static Symlink:</h3><pre>")
    try:
        from decouple import config as env_config
        subdomain_root = env_config("CPANEL_SUBDOMAIN_ROOT", default="/home/zaharaf1/fifa.zaharaflowers.com")
    except Exception:
        subdomain_root = os.environ.get("CPANEL_SUBDOMAIN_ROOT", "/home/zaharaf1/fifa.zaharaflowers.com")
    static_link = os.path.join(subdomain_root, "static")
    staticfiles_src = os.path.join(app_dir, "staticfiles")

    try:
        if os.path.lexists(static_link):
            if os.path.islink(static_link):
                output.append(f"Symlink already exists: {static_link} -> {os.readlink(static_link)}\n")
            elif os.path.isdir(static_link) and len(os.listdir(static_link)) == 0:
                os.rmdir(static_link)
                os.symlink(staticfiles_src, static_link)
                output.append(f"Replaced empty directory and created symlink: {static_link} -> {staticfiles_src}\n")
            else:
                output.append(f"WARNING: {static_link} exists and is not an empty directory. Remove it manually in File Manager.\n")
        else:
            os.symlink(staticfiles_src, static_link)
            output.append(f"Created symlink: {static_link} -> {staticfiles_src}\n")
        output.append("</pre><p class='success'>✔ Symlink step completed!</p>")
    except Exception as exc:
        output.append(f"Error creating symlink: {exc}\n</pre><p class='error'>✘ Symlink step failed.</p>")

    output.append(
        "<hr><p><b>Next Step:</b> Restore <code>passenger_wsgi.py</code> back to the default Django WSGI loader, "
        "click <b>Restart</b> in cPanel Setup Python App, and visit <b>https://fifa.zaharaflowers.com</b>.</p>"
    )
    output.append("</body></html>")

    return [("".join(output)).encode("utf-8")]
