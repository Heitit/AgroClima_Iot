"""AgroClima IoT - API Flask (Entregas 2 e 3).

Rotas do ESP32 usam o cabeçalho X-API-Key; rotas do painel usam sessão (login).
"""
import os
import secrets
from datetime import datetime, timedelta, timezone
from functools import wraps

from flask import Flask, g, jsonify, render_template, request, session
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import check_password_hash, generate_password_hash

app = Flask(__name__)
app.config.update(
    SECRET_KEY=os.getenv("SECRET_KEY", "dev-troque-isto"),
    SQLALCHEMY_DATABASE_URI=os.getenv("DATABASE_URL", "sqlite:///agroclima.db"),
    SQLALCHEMY_TRACK_MODIFICATIONS=False,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
)
db = SQLAlchemy(app)
OFFLINE_APOS_S = int(os.getenv("OFFLINE_APOS_S", "30"))


def agora():
    """UTC sem fuso (naive), padrão de armazenamento do projeto."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def iso(dt):
    return dt.isoformat() + "Z" if dt else None


# ----------------------------------------------------------------- modelos
class Usuario(db.Model):
    __tablename__ = "usuarios"
    id = db.Column(db.Integer, primary_key=True)
    nome = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    senha_hash = db.Column(db.String(255), nullable=False)
    perfil = db.Column(db.String(20), nullable=False, default="produtor")  # produtor | admin


class Dispositivo(db.Model):
    __tablename__ = "dispositivos"
    id = db.Column(db.Integer, primary_key=True)
    nome = db.Column(db.String(120), nullable=False)
    localizacao = db.Column(db.String(160))
    ativo = db.Column(db.Boolean, default=True, nullable=False)
    api_key = db.Column(db.String(64), unique=True, nullable=False)
    ultimo_contato = db.Column(db.DateTime)
    config = db.relationship("Configuracao", uselist=False, backref="dispositivo")


class Leitura(db.Model):
    __tablename__ = "leituras"
    id = db.Column(db.Integer, primary_key=True)
    dispositivo_id = db.Column(db.Integer, db.ForeignKey("dispositivos.id"), nullable=False, index=True)
    temperatura = db.Column(db.Float, nullable=False)
    umidade_ar = db.Column(db.Float, nullable=False)
    umidade_solo = db.Column(db.Float, nullable=False)
    luminosidade = db.Column(db.Float, nullable=False)
    rele = db.Column(db.Boolean)  # estado da bomba informado pelo ESP32
    data_hora = db.Column(db.DateTime, default=agora, nullable=False, index=True)


class Configuracao(db.Model):
    __tablename__ = "configuracoes"
    id = db.Column(db.Integer, primary_key=True)
    dispositivo_id = db.Column(db.Integer, db.ForeignKey("dispositivos.id"), unique=True, nullable=False)
    limiar_umidade_solo = db.Column(db.Float, default=30, nullable=False)
    histerese = db.Column(db.Float, default=15, nullable=False)  # faixa ideal = limiar + histerese
    modo_automatico = db.Column(db.Boolean, default=False, nullable=False)
    intervalo_s = db.Column(db.Integer, default=10, nullable=False)
    temp_min = db.Column(db.Float, default=10, nullable=False)
    temp_max = db.Column(db.Float, default=35, nullable=False)
    ar_min = db.Column(db.Float, default=40, nullable=False)
    ar_max = db.Column(db.Float, default=90, nullable=False)


class Acionamento(db.Model):
    __tablename__ = "acionamentos"
    id = db.Column(db.Integer, primary_key=True)
    dispositivo_id = db.Column(db.Integer, db.ForeignKey("dispositivos.id"), nullable=False, index=True)
    estado = db.Column(db.String(10), nullable=False)  # ligar | desligar
    origem = db.Column(db.String(12), nullable=False)  # manual | automatica
    usuario_id = db.Column(db.Integer, db.ForeignKey("usuarios.id"))
    executado = db.Column(db.Boolean, default=False, nullable=False)
    data_hora = db.Column(db.DateTime, default=agora, nullable=False)


# ------------------------------------------------------------ autenticação
def login_required(f):
    @wraps(f)
    def w(*a, **k):
        if not session.get("uid"):
            return jsonify(erro="não autenticado"), 401
        return f(*a, **k)
    return w


def admin_required(f):
    @wraps(f)
    @login_required
    def w(*a, **k):
        if session.get("perfil") != "admin":
            return jsonify(erro="acesso restrito ao administrador"), 403
        return f(*a, **k)
    return w


def device_required(f):
    @wraps(f)
    def w(*a, **k):
        d = Dispositivo.query.filter_by(api_key=request.headers.get("X-API-Key", ""), ativo=True).first()
        if not d:
            return jsonify(erro="chave de dispositivo inválida"), 401
        g.disp = d
        d.ultimo_contato = agora()
        return f(*a, **k)
    return w


def num(dados, chave, lo, hi, obrigatorio=True):
    v = dados.get(chave)
    if v is None and not obrigatorio:
        return None
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not (lo <= v <= hi):
        raise ValueError(f"campo '{chave}' deve ser número entre {lo} e {hi}")
    return float(v)


@app.errorhandler(ValueError)
def erro_valor(e):
    return jsonify(erro=str(e)), 400


# ------------------------------------------------------------------ regras
def dispositivo_atual():
    return Dispositivo.query.filter_by(ativo=True).order_by(Dispositivo.id).first()


def estado_desejado(disp_id):
    a = Acionamento.query.filter_by(dispositivo_id=disp_id).order_by(Acionamento.id.desc()).first()
    return a.estado if a else "desligar"


def registrar(disp_id, estado, origem, usuario_id=None):
    db.session.add(Acionamento(dispositivo_id=disp_id, estado=estado, origem=origem, usuario_id=usuario_id))


def aplicar_automacao(disp, leitura):
    """RF08: liga abaixo do limiar; desliga ao atingir limiar + histerese."""
    cfg = disp.config
    if not cfg.modo_automatico:
        return
    desejado = estado_desejado(disp.id)
    if leitura.umidade_solo < cfg.limiar_umidade_solo and desejado != "ligar":
        registrar(disp.id, "ligar", "automatica")
    elif leitura.umidade_solo >= cfg.limiar_umidade_solo + cfg.histerese and desejado == "ligar":
        registrar(disp.id, "desligar", "automatica")


def calcular_alertas(l, cfg):
    """RF11: variáveis fora da faixa configurada."""
    if l is None:
        return []
    out = []
    for chave, nome, v, lo, hi, u in (
        ("temperatura", "Temperatura", l.temperatura, cfg.temp_min, cfg.temp_max, "°C"),
        ("umidade_ar", "Umidade do ar", l.umidade_ar, cfg.ar_min, cfg.ar_max, "%"),
    ):
        if v < lo or v > hi:
            out.append({"variavel": chave, "mensagem": f"{nome} fora da faixa: {v:.1f}{u} (faixa {lo:g}–{hi:g}{u})"})
    if l.umidade_solo < cfg.limiar_umidade_solo:
        out.append({"variavel": "umidade_solo",
                    "mensagem": f"Solo seco: {l.umidade_solo:.0f}% (limiar {cfg.limiar_umidade_solo:g}%)"})
    return out


def leitura_json(l):
    return {"id": l.id, "temperatura": l.temperatura, "umidade_ar": l.umidade_ar,
            "umidade_solo": l.umidade_solo, "luminosidade": l.luminosidade,
            "rele": l.rele, "data_hora": iso(l.data_hora)}


def config_json(c):
    return {"limiar_umidade_solo": c.limiar_umidade_solo, "histerese": c.histerese,
            "modo_automatico": c.modo_automatico, "intervalo_s": c.intervalo_s,
            "temp_min": c.temp_min, "temp_max": c.temp_max, "ar_min": c.ar_min, "ar_max": c.ar_max}


def online(d):
    return bool(d.ultimo_contato and agora() - d.ultimo_contato < timedelta(seconds=OFFLINE_APOS_S))


# --------------------------------------------------------------------- web
@app.get("/")
def index():
    return render_template("index.html")


@app.post("/api/login")
def login():
    d = request.get_json(silent=True) or {}
    u = Usuario.query.filter_by(email=str(d.get("email", "")).lower()).first()
    if not u or not check_password_hash(u.senha_hash, str(d.get("senha", ""))):
        return jsonify(erro="e-mail ou senha inválidos"), 401
    session.clear()
    session.update(uid=u.id, perfil=u.perfil, nome=u.nome)
    return jsonify(nome=u.nome, perfil=u.perfil)


@app.post("/api/logout")
def logout():
    session.clear()
    return jsonify(ok=True)


@app.get("/api/me")
@login_required
def me():
    return jsonify(nome=session["nome"], perfil=session["perfil"])


# ------------------------------------------------------------ rotas do ESP32
@app.post("/api/leituras")
@device_required
def receber_leitura():
    d = request.get_json(silent=True) or {}
    l = Leitura(
        dispositivo_id=g.disp.id,
        temperatura=num(d, "temperatura", -40, 80),
        umidade_ar=num(d, "umidade_ar", 0, 100),
        umidade_solo=num(d, "umidade_solo", 0, 100),
        luminosidade=num(d, "luminosidade", 0, 100),
        rele=d.get("rele") if isinstance(d.get("rele"), bool) else None,
    )
    db.session.add(l)
    aplicar_automacao(g.disp, l)
    db.session.commit()
    return jsonify(ok=True, id=l.id), 201


@app.get("/api/comandos/pendente")
@device_required
def comando_pendente():
    a = (Acionamento.query.filter_by(dispositivo_id=g.disp.id, executado=False)
         .order_by(Acionamento.id).first())
    resp = {"comando": None, "intervalo_s": g.disp.config.intervalo_s}
    if a:
        a.executado = True
        resp["comando"] = a.estado
    db.session.commit()
    return jsonify(resp)


# ----------------------------------------------------------- rotas do painel
def reduzir(rows, maximo=300):
    """Média por blocos consecutivos para limitar pontos nos gráficos."""
    if len(rows) <= maximo:
        return rows
    tam = -(-len(rows) // maximo)
    out = []
    for i in range(0, len(rows), tam):
        bloco = rows[i:i + tam]
        n = len(bloco)
        m = Leitura(temperatura=sum(r.temperatura for r in bloco) / n,
                    umidade_ar=sum(r.umidade_ar for r in bloco) / n,
                    umidade_solo=sum(r.umidade_solo for r in bloco) / n,
                    luminosidade=sum(r.luminosidade for r in bloco) / n,
                    data_hora=bloco[n // 2].data_hora)
        out.append(m)
    return out


@app.get("/api/leituras")
@login_required
def historico():
    periodo = request.args.get("periodo", "hoje")
    ini = {"hoje": agora() - timedelta(hours=24),
           "7d": agora() - timedelta(days=7), "30d": agora() - timedelta(days=30)}.get(periodo)
    if ini is None:
        return jsonify(erro="periodo deve ser hoje, 7d ou 30d"), 400
    d = dispositivo_atual()
    rows = (Leitura.query.filter(Leitura.dispositivo_id == d.id, Leitura.data_hora >= ini)
            .order_by(Leitura.data_hora).all())
    return jsonify([leitura_json(r) for r in reduzir(rows)])


@app.get("/api/leituras/ultima")
@login_required
def ultima():
    l = Leitura.query.order_by(Leitura.id.desc()).first()
    return jsonify(leitura_json(l) if l else None)


@app.get("/api/estado")
@login_required
def estado():
    d = dispositivo_atual()
    l = Leitura.query.filter_by(dispositivo_id=d.id).order_by(Leitura.id.desc()).first()
    return jsonify(dispositivo=d.nome, online=online(d), ultimo_contato=iso(d.ultimo_contato),
                   leitura=leitura_json(l) if l else None, config=config_json(d.config),
                   bomba_desejada=estado_desejado(d.id), alertas=calcular_alertas(l, d.config))


@app.post("/api/comandos")
@login_required
def comando():
    d = dispositivo_atual()
    estado_cmd = (request.get_json(silent=True) or {}).get("estado")
    if estado_cmd not in ("ligar", "desligar"):
        return jsonify(erro="estado deve ser 'ligar' ou 'desligar'"), 400
    if not online(d):  # fluxo alternativo do UC04
        return jsonify(erro="dispositivo offline: comando não registrado"), 503
    registrar(d.id, estado_cmd, "manual", session["uid"])
    db.session.commit()
    return jsonify(ok=True), 201


@app.get("/api/acionamentos")
@login_required
def acionamentos():
    d = dispositivo_atual()
    rows = Acionamento.query.filter_by(dispositivo_id=d.id).order_by(Acionamento.id.desc()).limit(50).all()
    nomes = {u.id: u.nome for u in Usuario.query.all()}
    return jsonify([{"id": a.id, "estado": a.estado, "origem": a.origem, "executado": a.executado,
                     "usuario": nomes.get(a.usuario_id), "data_hora": iso(a.data_hora)} for a in rows])


@app.route("/api/config", methods=["GET", "PUT"])
@login_required
def config():
    c = dispositivo_atual().config
    if request.method == "PUT":
        d = request.get_json(silent=True) or {}
        campos = {"limiar_umidade_solo": (0, 100), "histerese": (1, 100), "intervalo_s": (2, 3600),
                  "temp_min": (-40, 80), "temp_max": (-40, 80), "ar_min": (0, 100), "ar_max": (0, 100)}
        for k, (lo, hi) in campos.items():
            v = num(d, k, lo, hi, obrigatorio=False)
            if v is not None:
                setattr(c, k, int(v) if k == "intervalo_s" else v)
        if "modo_automatico" in d:
            if not isinstance(d["modo_automatico"], bool):
                raise ValueError("modo_automatico deve ser booleano")
            c.modo_automatico = d["modo_automatico"]
        if c.temp_min >= c.temp_max or c.ar_min >= c.ar_max:
            db.session.rollback()
            raise ValueError("faixa mínima deve ser menor que a máxima")
        db.session.commit()
    return jsonify(config_json(c))


# --------------------------------------------------- administração (UC08)
@app.route("/api/usuarios", methods=["GET", "POST"])
@admin_required
def usuarios():
    if request.method == "POST":
        d = request.get_json(silent=True) or {}
        nome, email, senha = d.get("nome"), str(d.get("email", "")).lower(), d.get("senha")
        perfil = d.get("perfil", "produtor")
        if not nome or "@" not in email or not senha or len(senha) < 8 or perfil not in ("produtor", "admin"):
            return jsonify(erro="informe nome, e-mail, senha (mín. 8) e perfil válido"), 400
        if Usuario.query.filter_by(email=email).first():
            return jsonify(erro="e-mail já cadastrado"), 409
        db.session.add(Usuario(nome=nome, email=email, senha_hash=generate_password_hash(senha), perfil=perfil))
        db.session.commit()
        return jsonify(ok=True), 201
    return jsonify([{"id": u.id, "nome": u.nome, "email": u.email, "perfil": u.perfil} for u in Usuario.query.all()])


@app.route("/api/dispositivos", methods=["GET", "POST"])
@admin_required
def dispositivos():
    if request.method == "POST":
        d = request.get_json(silent=True) or {}
        if not d.get("nome"):
            return jsonify(erro="informe o nome"), 400
        disp = Dispositivo(nome=d["nome"], localizacao=d.get("localizacao"), api_key=secrets.token_hex(16))
        disp.config = Configuracao()
        db.session.add(disp)
        db.session.commit()
        return jsonify(id=disp.id, api_key=disp.api_key), 201
    return jsonify([{"id": x.id, "nome": x.nome, "localizacao": x.localizacao, "ativo": x.ativo,
                     "online": online(x)} for x in Dispositivo.query.all()])


# ---------------------------------------------------------------- inicialização
def seed():
    if not Usuario.query.first():
        email = os.getenv("ADMIN_EMAIL", "admin@agroclima.local")
        senha = os.getenv("ADMIN_SENHA", "admin12345")
        db.session.add(Usuario(nome="Administrador", email=email, perfil="admin",
                               senha_hash=generate_password_hash(senha)))
    if not Dispositivo.query.first():
        d = Dispositivo(nome="Estufa 1", localizacao="Estufa comunitária",
                        api_key=os.getenv("DEVICE_API_KEY", "agroclima-dev-key"))
        d.config = Configuracao()
        db.session.add(d)
    db.session.commit()


with app.app_context():
    db.create_all()
    seed()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "5000")), debug=os.getenv("FLASK_DEBUG") == "1")
