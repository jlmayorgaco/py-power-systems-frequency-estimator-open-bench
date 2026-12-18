FROM python:3.12-alpine
WORKDIR /app
COPY serve_lab.py /app/
COPY site /app/site
USER 65534:65534
EXPOSE 8911
ENTRYPOINT ["python","-B","serve_lab.py","site","--container"]
