# AGENTS.md — Nube

## Contexto

Nube es un agente de voz y expediente clínico multi-consultorio. Se rige por el playbook POPUPS (`https://github.com/Somospopups/Playbook-de-proyectos-POPUPS`): entrega ZIP + `PUBLICAR.bat`, píldora POPUPS en páginas públicas, opción gratuita por defecto, sin secretos en repo ni ZIP, y separación explícita entre demo y producción.

## Estructura

- `index.html`, `app.css`, `app.js`, `config.js`: frontend estático publicado en GitHub Pages desde la raíz de `main`.
- `backend/app/main.py`: API FastAPI.
- `backend/app/models.py`: esquema con `workspace_id` en toda tabla clínica.
- `backend/app/reasoning.py`: motor local de análisis; no añadir dependencias externas sin aprobación.
- `backend/tests`: pruebas de aislamiento, roles, CRUD y análisis.

## Comandos

```bash
cd backend && python -m pytest -q
python -m uvicorn app.main:app --port 8000
python -m http.server 5173   # desde la raíz, para el frontend
```

## Reglas

- No commitear ni empaquetar `*.db`, `.env`, tokens ni credenciales.
- Toda tabla clínica debe filtrarse por `workspace_id`; validar pertenencia en servidor, nunca confiar en el cliente.
- No afirmar funciones no implementadas (audio, WhatsApp, correo). La interfaz los declara como no disponibles.
- Cambios visuales: revisar desktop y móvil, contraste y `prefers-reduced-motion`.
- No cambiar el esquema de producción sin migración.
