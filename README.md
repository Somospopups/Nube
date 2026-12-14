# Nube

Agente de voz y expediente clínico para consultorios dentales. El odontólogo dicta o pega la consulta, Nube la organiza en una nota estructurada y separa las acciones concretas; el profesional revisa y confirma qué se guarda. Cada consultorio vive en su propio espacio de trabajo, aislado del resto.

> **Estado de esta entrega (v1.0.0):** fundación multi-espacio con autenticación, roles y aislamiento probado. El análisis de texto y la confirmación de acciones ya funcionan. La captura de audio (micrófono) y los envíos automáticos (WhatsApp, correo) **aún no** están incluidos: la interfaz los declara como no disponibles para no prometer lo que no existe.

## Arquitectura

```
index.html · app.css · app.js · config.js   → GitHub Pages (frontend)
backend/app/main.py                         → API (FastAPI)
backend/app/reasoning.py                    → motor local de análisis (sin servicios externos)
DATABASE_URL                                → SQLite en local, Postgres en producción
```

- **Frontend estático** en `main` / `(root)`, tal como pide el playbook POPUPS.
- **API** separada: autenticación, espacios, roles, notas y pacientes. En local corre con SQLite; en producción se lee `DATABASE_URL` y usa el mismo esquema sobre Postgres.
- **Motor de análisis** es local y determinista. No hay LLM externo obligatorio ni API de pago: el borrador se genera en la instancia.

## Inicio rápido

```bash
cd backend
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --port 8000
```

En otra terminal, servir la interfaz:

```bash
cd .. && python -m http.server 5173
```

Abrir `http://localhost:5173`. El frontend apunta a `http://localhost:8000`; para otro puerto, cambiar `window.NUBE_CONFIG.apiBase` en `config.js`.

## Pruebas

```bash
cd backend && python -m pytest -q
```

Cubren registro, login y cierre de sesión, creación y consulta de espacios, invitaciones (inmediata y pendiente), aislamiento entre espacios, roles, CRUD de notas, auditoría y el endpoint de análisis. La prueba de aislamiento verifica que un usuario no puede listar, leer, editar ni borrar una nota de otro espacio.

## Roles

| Rol | Puede |
|---|---|
| `owner` | Todo, incluido invitar/quitar miembros y borrar el espacio |
| `dentist` | Crear, editar y borrar notas y pacientes |
| `assistant` | Crear y editar notas; no puede borrar |

El espacio lo determina la sesión del usuario (`X-Workspace-Id` validado contra la pertenencia), nunca un campo enviado por el formulario.

## Producción (plan gratuito)

1. **Base de datos:** crear un proyecto Postgres gratuito (por ejemplo, Supabase) y copiar su cadena de conexión. Si la termina en `postgresql://`, reemplazar ese prefijo por `postgresql+psycopg://` para que el driver incluido sea el compatible con SQLAlchemy.
2. **API:** desplegar `backend/app/main.py` en un servicio gratuito tipo Render, con el comando `uvicorn app.main:app --host 0.0.0.0 --port $PORT`.
3. **Variables de entorno:** `DATABASE_URL` (cadena de Postgres), `ALLOWED_ORIGINS` (el dominio de Pages) y, opcionalmente, `SESSION_TTL_DAYS`.
4. **Frontend:** en `config.js`, cambiar `apiBase` por la URL pública del servicio y subir el cambio a `main`.

Límites reales de los planes gratuitos: la base puede pausarse con inactividad, el servicio puede tardar unos segundos en despertar y no hay disco persistente. Sirve para un piloto; con uso clínico real conviene evaluar un plan pago, con cifrado en reposo, copias y soporte.

## Seguridad y privacidad

- Contraseñas con PBKDF2-SHA256, salt por usuario e iteraciones altas; tokens de sesión guardados solo como hash.
- Tokens de API en `sessionStorage` y enviados por `Authorization: Bearer`; se descartan al cerrar sesión.
- Registro de auditoría por operación clínica (crear, editar, borrar, invitar, borrar espacio).
- Sin secretos en el repositorio: la cadena de conexión y las credenciales se configuran en el hosting.
- Los datos clínicos son sensibles. Antes de un uso real conviene revisar consentimiento informado, retención, cifrado en reposo, copias y notificación de brechas. En Argentina aplica la Ley 25.326; si hay clientes europeos, también el RGPD.

## Lo que queda para después

1. Captura de audio en el navegador y transcripción (con un proveedor o modelo local).
2. Borradores de WhatsApp listos para enviar (sin envío automático).
3. Gestión de miembros y planes (asientos) desde la interfaz.
4. Onboarding de autoservicio y alta de clínica.
