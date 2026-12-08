# Excel Agent — Fase 1 (Flujo determinista con LangGraph)

Proyecto educativo y funcional diseñado para aprender **LangGraph** desde sus fundamentos construyendo un flujo real de depuración de archivos Excel con información predial, **antes** de incorporar modelos de inteligencia artificial (LLMs), APIs o interfaces web.

---

## Objetivo de la Fase 1

Construir un primer grafo modular, verificable y determinista en LangGraph que:
1. Genera un archivo Excel de prueba con información predial ficticia (incluyendo números prediales de **30 dígitos con ceros iniciales** y **registros duplicados**).
2. Inspecciona el archivo original y calcula su huella `SHA-256` sin modificarlo.
3. Identifica registros duplicados por `numero_predial`.
4. Genera un archivo Excel depurado conservando `numero_predial` explícitamente como **texto (`@`)**.
5. Valida integridad, ausencia de duplicados, formato texto e inmutabilidad del archivo original.
6. Decide mediante una **conexión condicional (`Conditional Edge`)** si cierra el proceso con éxito (`finalize_success`) o con fallo (`finalize_failure`).
7. Exporta el diagrama **Mermaid** directamente desde el grafo compilado (`docs/graph.mmd`).

> **Alcance deliberado de esta fase:** No utiliza LLMs, sistemas multiagente, FastAPI, frontend ni ejecución dinámica de código.

---

## Estructura del proyecto

```text
05_Agente_IA_Excel/
├── .venv/                                # Entorno virtual aislado
├── .gitignore
├── pyproject.toml                        # Metadatos del proyecto y configuración de pytest
├── requirements.txt                      # Versiones compatibles documentadas
├── README.md                             # Esta guía educativa
├── data/
│   ├── input/
│   │   └── predios_prueba.xlsx           # Archivo original (NUNCA modificado por el grafo)
│   └── output/
│       └── predios_depurados.xlsx        # Archivo depurado generado
├── docs/
│   └── graph.mmd                         # Diagrama Mermaid exportado por LangGraph
├── src/
│   └── excel_agent/
│       ├── config.py                     # Rutas portables, constantes y logging en consola
│       ├── state.py                      # Estado compartido (`ExcelAgentState: TypedDict`)
│       ├── services/                     # Lógica de dominio Excel (desacoplada de LangGraph)
│       │   ├── excel_io.py               # Lectura/escritura segura (Pandas + OpenPyXL) y SHA-256
│       │   └── sample_data.py            # Generador de datos prediales ficticios
│       ├── nodes/                        # Nodos del grafo (reciben State y devuelven diffs)
│       │   ├── inspect_excel.py
│       │   ├── detect_duplicates.py
│       │   ├── generate_clean_excel.py
│       │   ├── validate_results.py
│       │   └── finalize.py               # Nodos terminales: finalize_success / finalize_failure
│       ├── graph/                        # Topología y compilación en LangGraph
│       │   ├── routing.py                # Función de Conditional Edge (`route_validation`)
│       │   └── builder.py                # StateGraph, compile() y exportación Mermaid
│       └── main.py                       # Demos de invoke(), stream() y fallo controlado
└── tests/
    ├── conftest.py                       # Fixtures aislados con `tmp_path`
    ├── test_sample_data.py
    ├── test_excel_io.py
    ├── test_nodes.py
    └── test_graph.py
```

---

## ¿Qué hace cada tecnología en este proyecto?

| Tecnología | Responsabilidad exacta |
|---|---|
| **Python estándar** | Entorno virtual (`venv`), rutas portables (`pathlib`), logs (`logging`), huella de integridad (`hashlib.sha256`) y tipado del estado (`TypedDict`, `Literal`, `Annotated`, `operator.add`). |
| **Pandas** | Lectura tabular en memoria (`read_excel(..., dtype={"numero_predial": str})`), detección de duplicados (`duplicated`) y depuración (`drop_duplicates`). |
| **OpenPyXL** | Control a nivel de celda `.xlsx`: escribe `numero_predial` con formato de texto explícito (`@`) para evitar truncamiento numérico y pérdida de ceros iniciales, y audita en disco que cada celda sea tipo string (`data_type == "s"`). |
| **LangGraph** | Orquestación basada en grafos con estado compartido: `StateGraph`, `Node`, `Edge`, `Conditional Edge`, `START`, `END`, `compile()`, `invoke()`, `stream()` y `draw_mermaid()`. |
| **Pytest** | Pruebas unitarias y de integración aisladas con `tmp_path`. |

---

## Conceptos clave de LangGraph explicados

- **`State` ([state.py](src/excel_agent/state.py))**: Es el expediente compartido (`ExcelAgentState`) que recorre todo el grafo.
  - Los campos normales (como `total_rows` o `status`) funcionan por **reemplazo** (`LastValue`).
  - El campo `execution_log: Annotated[list[str], operator.add]` usa un **reducer** (`BinaryOperatorAggregate`): cada nodo devuelve solo una lista con su mensaje y LangGraph la concatena automáticamente al historial.
  - **Buena práctica:** solo se guardan metadatos livianos y serializables (rutas, contadores, listas, booleanos), nunca un `DataFrame` completo.
- **`StateGraph` ([builder.py](src/excel_agent/graph/builder.py))**: El constructor donde declaras qué `State` usará el grafo, registras los nodos y defines las conexiones.
- **`Node` (`src/excel_agent/nodes/`)**: Una función de Python que recibe el `State` actual y devuelve un diccionario parcial (*diff*) únicamente con los campos que produjo o modificó. Ningún nodo llama directamente a otro nodo.
- **`START` y `END`**: Marcadores especiales que indican el punto de entrada y el punto de salida del grafo.
- **`Edge` (`add_edge`)**: Conexión fija entre dos nodos (después de `A`, siempre sigue `B`).
- **`Conditional Edge` (`add_conditional_edges` + [routing.py](src/excel_agent/graph/routing.py))**: Conexión dinámica controlada por una función (`route_validation`) que **lee** el `State` sin modificarlo y devuelve la etiqueta de la rama (`"success"` o `"failure"`).
- **`compile()`**: Valida la topología del `StateGraph` y genera el grafo ejecutable.
- **`invoke()` vs. `stream()` ([main.py](src/excel_agent/main.py))**:
  - `invoke(estado_inicial)` ejecuta el grafo completo de una vez y retorna el **estado final**.
  - `stream(estado_inicial, stream_mode="updates")` emite un evento cada vez que un nodo termina, permitiéndote ver **en vivo qué campos actualizó cada nodo**.

### ¿Por qué usar LangGraph en lugar de solo funciones tradicionales de Python?
1. **Topología explícita y visualizable:** el flujo no queda oculto en `if/else` anidados y puede exportarse a Mermaid directamente desde el código.
2. **Observabilidad paso a paso (`stream()`):** permite auditar exactamente qué nodo cambió qué parte del estado.
3. **Preparado para ciclos y agentes IA:** en fases posteriores podrás conectar ramas de reintento, llamadas a herramientas con LLM o pausas con confirmación humana (*Human-in-the-Loop*) sin reescribir la lógica de Excel en `services/`.

---

## Flujo del grafo y evolución del estado

```mermaid
flowchart TD
    __start__([__start__]) --> inspect_excel[inspect_excel]
    inspect_excel --> detect_duplicates[detect_duplicates]
    detect_duplicates --> generate_clean_excel[generate_clean_excel]
    generate_clean_excel --> validate_results[validate_results]
    validate_results -. success .-> finalize_success[finalize_success]
    validate_results -. failure .-> finalize_failure[finalize_failure]
    finalize_success --> __end__([__end__])
    finalize_failure --> __end__
```

*(El archivo [docs/graph.mmd](docs/graph.mmd) contiene el diagrama exacto generado por `compiled_graph.get_graph().draw_mermaid()`.)*

### Cómo evoluciona el `State` en una ejecución normal
1. **`inspect_excel`** → agrega `available_sheets=['predios']`, `columns` (7 columnas), `total_rows=10`, `original_sha256`.
2. **`detect_duplicates`** → agrega `duplicate_count=3`, `unique_rows=7` y la lista de `duplicate_predial_numbers`.
3. **`generate_clean_excel`** → bloquea cualquier intento de sobrescribir el original y agrega `output_created=True`, `output_rows=7`.
4. **`validate_results`** → verifica 5 reglas (SHA-256 original intacto, existencia de salida, 0 duplicados, formato texto `@` con OpenPyXL y `output_rows >= min_expected_rows`) y fija `validation_passed`.
5. **`route_validation` (Conditional Edge)**:
   - Si `validation_passed=True` → **`finalize_success`** (`status="completed"`).
   - Si `validation_passed=False` → **`finalize_failure`** (`status="failed"` con detalle de `validation_errors`).

### Escenario de fallo controlado
Para comprobar la arista condicional sin corromper archivos reales, `main.py` ejecuta una demostración adicional con `min_expected_rows=50`. Como el archivo depurado tiene 7 predios únicos, `validate_results` marca `validation_passed=False` y LangGraph desvía automáticamente el flujo hacia `finalize_failure`, dejando el archivo original intacto.

---

## Requisitos y versiones documentadas

- **Python**: `>= 3.12` *(entorno verificado localmente con Python `3.14.4`)*.
- **Dependencias directas** ([requirements.txt](requirements.txt)):
  - `langgraph==1.2.25`
  - `langgraph-checkpoint-sqlite==3.1.3` *(persistencia SQLite, `interrupt()` y Time-Travel)*
  - `langchain-openai==1.8.7` *(conexión compatible con OpenRouter)*
  - `python-dotenv==1.2.4` *(carga segura de `.env`)*
  - `duckdb==2.0.1` *(consultas SQL analíticas en memoria, solo lectura)*
  - `pandas==3.1.2`
  - `openpyxl==3.1.5`
  - `fastapi==0.165.2`, `uvicorn==0.56.0`, `python-multipart==0.0.34` *(API REST + Streaming SSE)*
  - `pytest==9.2.0`

---

## Fase 2 — Agente inteligente multi-archivo con OpenRouter y LangGraph

La Fase 2 extiende la base determinista de la Fase 1 (sin modificarla ni romperla) incorporando capacidades agénticas avanzadas de **LangGraph**:

### Capacidades incorporadas en Fase 2
- **Conexión segura a OpenRouter ([llm.py](src/excel_agent/llm.py))**: lee `OPENROUTER_API_KEY` y `OPENROUTER_MODEL` desde `.env` (plantilla en [.env.example](.env.example)), permitiendo cambiar entre modelos (`openai/gpt-4o-mini`, `google/gemini-2.5-flash`, `anthropic/claude-3.5-sonnet`, etc.) sin tocar código.
- **Workspace multi-archivo y Perfilador automático ([workspace.py](src/excel_agent/services/workspace.py), [profiler.py](src/excel_agent/services/profiler.py))**: soporta múltiples `.xlsx` simultáneos en `inputs/` (inmutables con huella `SHA-256`), salidas versionadas en `outputs/`, auto-detección de columnas identificadoras (formato texto `@`) y resumen compacto de esquemas para el LLM.
- **Herramientas seguras sin `exec()` ([excel_operations.py](src/excel_agent/services/excel_operations.py), [excel_tools.py](src/excel_agent/tools/excel_tools.py))**:
  - `list_workspace_files`: inspecciona archivos, hojas y tablas SQL disponibles.
  - `query_excel_sql`: consultas analíticas multi-archivo en **DuckDB** (estrictamente `SELECT`/`WITH`, bloqueando escritura y acceso a archivos del sistema).
  - `export_query_to_excel`: exporta resultados SQL a un Excel multi-hoja preservando columnas texto `@`.
  - `compare_excel_files`: genera un reporte **Diff** multi-hoja (`Resumen_Diff`, `Celdas_Modificadas`, `Solo_En_Base`, `Solo_En_Comparado`).
  - `join_excel_files`: cruces `LEFT/INNER/RIGHT/OUTER` entre archivos Excel.
  - `deduplicate_excel_file`: depuración con reporte multi-hoja auditable.
- **Grafo agéntico LangGraph ([agent/builder.py](src/excel_agent/agent/builder.py), [docs/agent_graph_v2.mmd](docs/agent_graph_v2.mmd))**:
  - **`add_messages`**: reducer nativo de LangGraph para `HumanMessage`, `AIMessage` y `ToolMessage`.
  - **Planificación con *Structured Output* (`ExecutionPlan`)**: el nodo `planner` decide entre ruta `direct`, `subgraph` o `execute`.
  - **Composición de Subgrafo**: cuando se solicita depuración predial estándar, invoca directamente el **grafo compilado de Fase 1**.
  - **`ToolNode`**: ejecuta herramientas seguras en bucle junto a `executor`.
  - **Ciclo de Autocorrección (`verifier` → `executor`)**: audita inmutabilidad `SHA-256`, formato texto `@` y errores de herramientas; si algo falla, reenvía el diagnóstico al ejecutor hasta `max_retries`.

### Ejecutar la Fase 2

**1. Demo educativa offline (sin gastar créditos de OpenRouter):**
```powershell
$env:PYTHONPATH="src"
.venv\Scripts\python.exe -m excel_agent.agent.demo
```

**2. Ejecución real con OpenRouter (copiando `.env.example` a `.env` con tu clave):**
```powershell
$env:PYTHONPATH="src"
.venv\Scripts\python.exe -m excel_agent.agent.demo --live "Compara predios_2025 y avaluos_2026 por numero_predial y genera un reporte"
```

---

## Fase 3 — Superpoderes avanzados de LangGraph

La Fase 3 añade capacidades de producción nativas de **LangGraph** en [persistence.py](src/excel_agent/agent/persistence.py), [builder.py](src/excel_agent/agent/builder.py) y [demo_phase3.py](src/excel_agent/agent/demo_phase3.py):

1. **Persistencia SQLite por sesión (`SqliteSaver` + `thread_id`)**: cada nodo guarda automáticamente su *checkpoint* en SQLite; el agente puede pausarse, reiniciarse y retomar exactamente donde quedó.
2. **`Human-in-the-Loop` (`interrupt()` + `Command(resume=...)`)**: el nodo `human_approval` pausa la ejecución ante operaciones sensibles (`requires_human_approval=True`) y acepta tres decisiones humanas: `approve`, `modify` (vuelve a `planner`) o `reject` (cancela sin crear archivos).
3. **Memoria a largo plazo (`LangGraph Store` / `DomainMemoryStore`)**: persiste reglas de negocio por usuario entre distintas sesiones (ej. *"trata siempre `numero_predial` como texto"*) y las inyecta automáticamente al `planner` y `executor`.
4. **Time-Travel (`get_state_history` + `update_state` + replay)**: permite listar toda la línea de tiempo de checkpoints de una sesión, retroceder y bifurcar una nueva ejecución sin borrar la historia original.
5. **Streaming multi-modo (`updates` + `custom`)**: emite eventos de progreso porcentual mediante `get_stream_writer()`, listos para conectarse a SSE en la Fase 4 (FastAPI).

**Ejecutar la demo de los 4 superpoderes (sin gastar créditos):**
```powershell
$env:PYTHONPATH="src"
.venv\Scripts\python.exe -m excel_agent.agent.demo_phase3
```

---

## Fase 4 — Backend API FastAPI + Streaming SSE

La Fase 4 expone todo el motor LangGraph como un servicio web moderno en [src/excel_agent/api/app.py](src/excel_agent/api/app.py):

- **Gestión de archivos Excel**: carga múltiple (`POST /api/workspaces/{id}/files/upload`), semilla demo en 1 clic (`POST /seed-demo`), vista previa JSON tabular (`GET /files/{scope}/{filename}/preview`) y descarga de `.xlsx` (`GET /files/output/{filename}/download`).
- **Streaming SSE en vivo (`POST /chat/stream` y `POST /resume/stream`)**: transmite en tiempo real `event: progress` (porcentaje), `event: node_update` (nodo y cambios de estado), `event: interrupt` (solicitud de aprobación humana) y `event: done`.
- **Superpoderes vía REST**: historial de checkpoints (`GET /history`), Time-Travel (`POST /time-travel`), diagrama Mermaid en vivo (`GET /graph/mermaid`) y CRUD de reglas de memoria (`GET/POST/DELETE /api/memory/{user_id}/rules`).

**Levantar el servidor FastAPI localmente:**
```powershell
$env:PYTHONPATH="src"
.venv\Scripts\python.exe -m excel_agent.api.server
```
*(Documentación interactiva Swagger disponible en `http://127.0.0.1:8000/docs`.)*

---

## Fase 5 — Interfaz Web Moderna (React + TypeScript + Vite + Tailwind CSS)

La carpeta [frontend/](frontend/) implementa un **workspace interactivo de 3 paneles** conectado al backend FastAPI vía REST y **SSE en vivo**:

1. **Panel izquierdo ([FileSidebar.tsx](frontend/src/components/FileSidebar.tsx))**: carga Drag & Drop de múltiples `.xlsx`, botón de **Demo Predial (2 Excel)** en 1 clic, badge de integridad `SHA-256`, descarga de resultados `.xlsx` y gestor de **Memoria a largo plazo (`LangGraph Store`)**.
2. **Panel central ([ChatPanel.tsx](frontend/src/components/ChatPanel.tsx))**: chat en lenguaje natural, barra de progreso porcentual y trazado en vivo nodo por nodo (`SSE`), y tarjeta interactiva de **Aprobación Humana (`interrupt()`)** con botones *Aprobar*, *Solicitar ajuste* y *Cancelar*.
3. **Panel derecho ([ResultsPanel.tsx](frontend/src/components/ResultsPanel.tsx))**:
   - **Datos / Diff**: visor tabular con selector de hojas, buscador, distintivo `@` en columnas protegidas como texto y resaltado visual de cambios (`valor_base` / `valor_comparado`).
   - **Gráfico**: gráfica interactiva automática (Recharts) sobre columnas numéricas.
   - **Inspector LangGraph**: diagrama **Mermaid** en vivo + línea de tiempo de checkpoints SQLite con botón **Replay (*Time-Travel*)**.

### Ejecutar la aplicación completa (Backend + Frontend)

1. **Terminal 1 — Backend FastAPI (`http://127.0.0.1:8000`):**
   ```powershell
   $env:PYTHONPATH="src"
   .venv\Scripts\python.exe -m excel_agent.api.server
   ```
2. **Terminal 2 — Frontend React (`http://localhost:5173`):**
   ```powershell
   cd frontend
   npm install
   npm run dev
   ```
3. Abre `http://localhost:5173` en tu navegador. *(Recuerda crear tu `.env` a partir de `.env.example` con tu `OPENROUTER_API_KEY` para chatear con OpenRouter en vivo.)*

---

## Instalación, ejecución y pruebas (Fases 1 a 5)

### 1. Crear el entorno virtual e instalar dependencias

**En Windows (PowerShell):**
```powershell
python -m venv .venv
.venv\Scripts\pip.exe install -r requirements.txt
```

**En Linux / macOS:**
```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

### 2. Ejecutar las demostraciones del grafo (`invoke`, `stream`, fallo controlado y Mermaid)

**En Windows (PowerShell):**
```powershell
$env:PYTHONPATH="src"
.venv\Scripts\python.exe -m excel_agent.main
```

**En Linux / macOS:**
```bash
PYTHONPATH=src .venv/bin/python -m excel_agent.main
```

### 3. Ejecutar las pruebas automatizadas (`pytest`)

**En Windows (PowerShell):**
```powershell
.venv\Scripts\pytest.exe
```

**En Linux / macOS:**
```bash
.venv/bin/pytest
```

---

## Próximos pasos (Fases futuras)

Gracias a la separación entre `services/`, `nodes/` y `graph/`, en las siguientes fases podrás evolucionar **Excel Agent** progresivamente hacia:
- **Fase 2:** Incorporar un LLM que interprete instrucciones en lenguaje natural sobre qué operaciones aplicar al Excel (sin ejecutar código arbitrario).
- **Fase 3:** Agregar *checkpointing* y aprobación humana (*Human-in-the-Loop*) antes de generar archivos finales.
- **Fase 4:** Exponer el grafo como servicio o interfaz interactiva cuando la lógica del agente esté madura.
