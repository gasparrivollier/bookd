# Rediseño de clubes: plan de implementación

> **Para quien ejecute:** usar superpowers:subagent-driven-development (recomendado) o superpowers:executing-plans. Los pasos usan casillas `- [ ]`.

**Meta:** clubes con varios admins, historial de libros, reseñas propias del club, estadísticas y rankings, carga de historial y una carga única de datos de un club.

**Arquitectura:** el club deja de depender de `ShelfEntry.club_id`: las reseñas del club viven en la tabla nueva `club_reviews`, ligadas a cada libro del club (`club_books`). La ventana de lectura es el libro abierto (`finished_at IS NULL` y no historial). Servicios en `bookd/clubs.py` (miembros, admins, libros), `bookd/club_reviews.py` (reseñas) y `bookd/club_stats.py` (cálculos); rutas y plantillas en `bookd/routes/clubs.py` y `bookd/templates/_club_*.html`. Pop-ups con htmx que reemplazan `<main>` sin tocar el historial (ya existe en `_review_sheet.html`).

**Stack:** FastAPI, SQLAlchemy 2, Alembic, Jinja2 + htmx, pytest, Playwright (e2e), ruff.

**Diseño:** `docs/superpowers/specs/2026-12-31-clubs-rework-design.md`. Los borradores visuales están en un lienzo privado del autor; el diseño escrito es suficiente para implementar.

## Restricciones globales
- UI en español con voseo («Escribí», «Elegí»). Íconos solo con `icon()` (Phosphor). Sin librerías JS nuevas.
- **Promedios exactos** (regla de toda la app): como número, de **1 a 2 decimales** sin redondear a media estrella (`4.0`, `4.5`, `4.25`, `4.33`); sin promedio → `—`. Se calculan sobre `half_stars` originales. Solo las estrellas dibujadas redondean.
- **Ningún dato de un club real** (nombres, handles, títulos, puntajes) en el repositorio, ni en código, ni en tests, ni en commits. Los tests usan datos inventados.
- Migraciones: `0008` (esquema) y `0009` (carga). Revisar siempre contra qué base se corre `alembic` (usar una base descartable, nunca la de desarrollo ni producción).
- Cada tarea termina con `uv run ruff check . && uv run ruff format --check . && uv run pytest -q` en verde, y un commit que termina con las dos líneas de atribución del proyecto.
- Nada se mergea ni se publica sin el OK explícito del usuario. Producción requiere respaldo de la base antes de desplegar `0008`.

## Review Focus (casos que los tests de cada tarea deben fijar)
1. Releer o editar la reseña personal **no** cambia ni borra reseñas de club ya cerradas (T5).
2. Dos clubes con el mismo libro abierto: guardar refleja en **ambos**; cerrar uno no toca al otro (T5).
3. Salir o ser sacado: las reseñas quedan en estadísticas; el último admin no puede irse ni dejar el rol con otros miembros; el único miembro que sale borra el club (T3).
4. La migración `0008` pasa cada reseña con `club_id` al `club_book` correcto y deja un admin por club; el `downgrade` restaura `admin_id` (T1).
5. Promedios con 0, 1 o muchos puntajes; empate en rankings; un libro con 1 solo puntaje no entra a rankings (T2, T6).
6. Designar el mismo libro dos veces seguidas no abre otra ventana; el proponente debe ser miembro (T4).

---

### Tarea 1: Esquema, modelos y migración 0008

**Archivos:** Modificar `bookd/models.py`; crear `alembic/versions/0008_clubs_rework.py`; probar en `tests/test_club_migration.py`.

**Interfaces — produce:**
- `ClubMember.is_admin: bool` (default false). `Club.admin_id` **se elimina**; el admin existente pasa a `is_admin=true`.
- `ClubBook.chosen_by_id: int | None` (ahora admite nulo), `ClubBook.proposed_by_id: int | None` (FK `users.id`, `ON DELETE SET NULL`), `ClubBook.is_history: bool` (default false); relación `proposed_by: User | None`. Ventana abierta ⇔ `finished_at IS NULL AND NOT is_history`.
- `ClubReview` (`club_reviews`): `id`, `club_book_id` (FK cascade), `user_id` (FK cascade), `half_stars: int | None` (1..10), `review: str | None`, `favorite: bool`, `read_at: datetime | None`, `late: bool`, `entered_by_id: int | None` (FK users, SET NULL; distinto de `user_id` ⇒ lo cargó un admin), `created_at`, `updated_at`; único `(club_book_id, user_id)`.

- [ ] **Paso 1: test de migración (rojo).** En una base descartable (`bookd_scratch`, creada y borrada por el test): migrar a `0007`, insertar con SQL un club con admin y 2 miembros, un `club_book` abierto y otro cerrado, y reseñas en `shelf_entries` con `club_id` (una para cada libro del club, una de un usuario que ya no es miembro), migrar a `0008` y afirmar: el admin tiene `is_admin`; existe una fila `club_reviews` por reseña con el libro correcto, mismo `half_stars`/`review`/`favorite`/`read_at`, `late=false`; la reseña de un libro cerrado sigue en su `club_book`; `clubs.admin_id` ya no existe; `downgrade` a `0007` restaura `admin_id` con el admin. Run: `uv run pytest tests/test_club_migration.py -q` → falla.
- [ ] **Paso 2:** actualizar `models.py` con las interfaces de arriba; mantener `ShelfEntry.club_id` (queda sin uso, se elimina en una limpieza futura).
- [ ] **Paso 3:** escribir `0008` (`down_revision = "0007"`): agregar columnas, crear la tabla, **backfill** (el `club_book` de una reseña es el de su `club_id` y `book_id`; si hay varios, el más reciente que empezó antes del `updated_at` de la reseña), `chosen_by_id` nullable, copiar `admin_id` a `club_members.is_admin`, quitar `admin_id`. `downgrade` simétrico.
- [ ] **Paso 4:** `uv run pytest tests/test_club_migration.py -q` → verde; `uv run alembic heads` → `0008 (head)` (con `DATABASE_URL` apuntando a la base descartable). Commit.

---

### Tarea 2: Promedios exactos en toda la app

**Archivos:** Modificar `bookd/templating.py`; `tests/test_templating.py` (o donde viva el test de `avg_stars`), `tests/test_profile.py`, `tests/test_book_page.py`, plantillas que usan `avg_stars`.

**Interfaces — produce:** `format_average(value: float | None) -> str` en `bookd/templating.py`: `None → "—"`; si no, el valor con **2 decimales máximo**, quitando ceros de la derecha pero dejando **al menos 1 decimal** (`4.0`, `4.5`, `4.25`, `4.33`, `3.67`). El filtro Jinja `avg_stars` pasa a usar `format_average` (se conserva el nombre para no tocar plantillas).

- [ ] **Paso 1 (rojo):** tests parametrizados de `format_average`: `(None,"—") (4.0,"4.0") (4.5,"4.5") (4.25,"4.25") (13/3,"4.33") (3.666,"3.67") (4.001,"4.0")`; y un test de página: un libro con puntajes 9 y 8 (media 4.25) muestra `4.25` en la ficha, no `4.3`.
- [ ] **Paso 2:** implementar y apuntar el filtro; revisar que la estantería (`profile.html`, `general`) use el mismo filtro (promedio de `half_stars / 2`, no el redondeado).
- [ ] **Paso 3:** actualizar los tests viejos que esperaban un decimal. Verde. Commit.

---

### Tarea 3: Miembros, admins, salir y sacar

**Archivos:** Modificar `bookd/clubs.py`; probar en `tests/test_clubs.py`.

**Interfaces — produce (en `bookd/clubs.py`):**
- `is_admin(db, user, club) -> bool`
- `club_members(db, club) -> list[ClubMember]` (admins primero, luego por `joined_at`)
- `set_admin(db, acting: User, club, target: User, value: bool) -> None` — `PermissionError` si `acting` no es admin; `ValueError` si `target` no es miembro o si dejaría al club sin admin.
- `remove_member(db, acting: User, club, target: User) -> None` — solo admins; `ValueError` si `target` es el último admin.
- `leave_club(db, user, club) -> bool` — `True` si el club se borró (era el único miembro); `ValueError` si es el último admin y quedan otros miembros.
- `create_club` crea al creador con `is_admin=True`. `join_club` crea miembros sin admin.
- Se reemplazan todos los usos de `club.admin_id` por `is_admin(...)`.

- [ ] **Paso 1 (rojo):** tests: crear club ⇒ creador admin; admin nombra y quita admin; no-admin recibe `PermissionError`; quitar el último admin ⇒ `ValueError`; sacar a un miembro conserva sus `club_reviews` (se crea una a mano); salir siendo el único admin con otros miembros ⇒ `ValueError`; ser el único miembro y salir ⇒ club borrado (y sus libros y reseñas en cascada); reingresar con el link vuelve como miembro común.
- [ ] **Paso 2:** implementar. Verde. Commit.

---

### Tarea 4: Designar libro, proponente e historial

**Archivos:** Modificar `bookd/clubs.py`; probar en `tests/test_clubs.py`.

**Interfaces — consume:** T1, T3. **Produce:**
- `designate_book(db, acting, club, book, proposed_by: User | None = None) -> ClubBook` — solo admins (`PermissionError`); el proponente debe ser miembro (`ValueError`); cierra el libro abierto (`finished_at=ahora`); si `book` ya es el abierto, lo devuelve sin abrir otra ventana (y actualiza `proposed_by` si se pasó). `chosen_by_id = acting.id`. Reemplaza a `set_current_book` (que se elimina junto con sus usos).
- `add_history_book(db, acting, club, book, proposed_by: User | None, month: int, year: int, scores: dict[int, int | None]) -> ClubBook` — solo admins; mes 1–12, año 1900–año actual (`ValueError`); crea `ClubBook(is_history=True, chosen_by_id=None, started_at=finished_at=día 15 a las 12:00 UTC)`; por cada `user_id → half_stars` (1..10, miembro) crea `ClubReview(late=True, entered_by_id=acting.id, read_at=esa fecha)`; `None` no crea reseña.
- `current_book(db, club) -> ClubBook | None` (abierto, no historial) y `club_books(db, club) -> list[ClubBook]` (todos, del más reciente al más antiguo por `finished_at or started_at`).

- [ ] **Paso 1 (rojo):** tests: designar cierra el anterior y registra `chosen_by` y `proposed_by`; mismo libro dos veces ⇒ una sola ventana; proponente no miembro ⇒ `ValueError`; no-admin ⇒ `PermissionError`; historia: queda ordenada por fecha entre los demás, con reseñas `late` y `entered_by`; mes 13 ⇒ `ValueError`; el historial **nunca** es `current_book`.
- [ ] **Paso 2:** implementar. Verde. Commit.

---

### Tarea 5: Reseñas del club

**Archivos:** Crear `bookd/club_reviews.py`; modificar `bookd/routes/books.py` (`save_review`); probar en `tests/test_club_reviews.py`.

**Interfaces — consume:** T1, T4; `bookd.shelf.set_state/set_review`. **Produce:**
- `save_club_review(db, user, club, club_book, half_stars: int | None, text: str | None, *, favorite: bool = False, finished_on: date | None = None, reread: bool = False) -> ClubReview`
  - Si `club_book` es el **abierto**: hace `set_state(read)` + `set_review(...)` personal (igual que hoy) y crea o actualiza la `ClubReview` con los mismos valores (`late=False`). Siempre editable mientras la ventana siga abierta.
  - Si **no** es el abierto (cerrado o historial): es **tardía**. Se permite solo si el usuario **no** tiene `ClubReview` para ese libro, o si la que tiene la cargó un admin (`entered_by_id` distinto de `user_id`), que reemplaza dejando `entered_by_id = user.id`. Si no, `PermissionError`. **No toca la reseña personal ni la estantería.** `late=True`, `read_at = finished_on` o la fecha del libro.
  - `ValueError` si `user` no es miembro, o por puntaje/texto/fecha inválidos (mismas reglas que `set_review`).
- `mirror_personal_review(db, user, book) -> int` — para cada club del que `user` es miembro cuyo libro abierto es `book`, crea o actualiza su `ClubReview` con los valores de la entrada personal; devuelve cuántos. Se llama desde `routes/books.py:save_review` tras guardar.
- `reviews_of(db, club_book) -> list[ClubReview]` (con texto o puntaje; incluye a quienes ya no son miembros) y `review_progress(db, club_book) -> tuple[int, int]` (reseñas, miembros actuales).

- [ ] **Paso 1 (rojo):** tests por regla: guardar en ventana abierta crea personal y de club; editar de nuevo actualiza la misma fila; guardar la personal desde `/libro/{id}/resena` con un club abierto crea/actualiza la del club; con **dos clubes** abiertos del mismo libro se reflejan en ambos; cerrar uno (designar otro libro) y editar la personal **no** cambia su copia; releer (`relectura=1`) no toca clubes cerrados; tardía: crea solo `ClubReview`, no crea `ShelfEntry` si no existía y no cambia la personal si existía; segunda tardía del mismo usuario ⇒ `PermissionError`; reseña cargada por un admin sí puede cambiarla la persona; no miembro ⇒ `ValueError`.
- [ ] **Paso 2:** implementar y conectar `mirror_personal_review` en `save_review`. Verde. Commit.

---

### Tarea 6: Estadísticas

**Archivos:** Crear `bookd/club_stats.py`; probar en `tests/test_club_stats.py`.

**Interfaces — consume:** T4, T5. **Produce** (dataclasses inmutables):
- `book_average(db, club_book) -> tuple[float | None, int]` — (promedio en estrellas = media de `half_stars/2`, cantidad de puntajes).
- `club_summary(db, club) -> ClubSummary(books: int, reviews: int, average: float | None, months: int)` — solo libros **cerrados e historial**; `months` = meses desde el primer libro hasta hoy (mínimo 1 si hay libros, 0 si no).
- `rankings(db, club, limit: int = 3) -> tuple[list[BookScore], list[BookScore]]` — (más gustados, menos gustados), `BookScore(club_book, average, raters)`; solo libros cerrados/historial con **al menos 2 puntajes**; sin repetir un libro en ambas listas; empates por título.
- `member_stats(db, club) -> list[MemberStat]` — `MemberStat(user, is_admin, reviews: int, average: float | None, proposed: int)`; incluye solo miembros actuales.
- `highlights(db, club) -> Highlights(highest: MemberStat | None, toughest: MemberStat | None, best_book_proposer: User | None)`; `None` con menos de 2 miembros con promedio.

- [ ] **Paso 1 (rojo):** tests con datos inventados (3 miembros, 5 libros): promedios exactos (`4.25`), el libro abierto **no** cuenta en resumen ni rankings pero `book_average` sí lo calcula; un libro con 1 puntaje no rankea; con menos de 6 libros las dos listas no se solapan; ex-miembro cuenta en el promedio del libro pero no aparece en `member_stats`; club vacío ⇒ ceros y `None`.
- [ ] **Paso 2:** implementar con consultas agregadas (sin un `SELECT` por libro). Verde. Commit.

---

### Tarea 7: Mis clubes, estructura del club y pestaña «Leyendo»

**Archivos:** Modificar `bookd/routes/clubs.py`; `bookd/templates/club_list.html`, `club.html`; crear `_club_header.html`, `_club_leyendo.html`, `_club_sheet_designar.html`; `bookd/static/style.css`; probar en `tests/test_club_pages.py`.

**Rutas (consumen T3–T5):**
- `GET /club` — **siempre** la lista «Mis clubes» (se quita la redirección con un solo club): una tarjeta por club con libro actual, «N de M reseñas» y la etiqueta «Falta tu reseña»/«Ya reseñaste»; abajo «Crear un club» y «Unirme con un link». Sin clubes: mismo layout con texto de bienvenida.
- `POST /club/unirse` (campo `link`): extrae el token de una URL o texto y redirige a `/club/unirse/{token}` (vacío o inválido ⇒ 400 con mensaje).
- `GET /club/{id}?vista=leyendo|historial|miembros|resumen` (por defecto `leyendo`; otro valor ⇒ `leyendo`) y `hoja=designar|agregar|resena` (+ `libro={club_book_id}`, `q`).
- `POST /club/{id}/designar` (`ol_id`, `propuesto_por`: id de usuario, opcional) → `designate_book`; 403 a no admins; vuelve a `/club/{id}`.
- `POST /club/{id}/libro/{club_book_id}/resena` → `save_club_review`; usa `_review_sheet.html` con `sheet_action` y `sheet_close` del club.
- `POST /club/{id}/salir` → `leave_club` (menú de tres puntos); si el club se borró, redirige a `/club`.
- Encabezado común: «‹ Mis clubes», nombre del club, número de miembros, menú `⋯` con «Salir del club» (mismo patrón `details.more` del perfil) y las cuatro pestañas.

**«Leyendo»:** libro actual con portada, «Propuesto por X · Designado por Y · desde {fecha}», «N de M reseñas», **tu reseña una sola vez** (tarjeta con botón «Escribir/Editar mi reseña» que abre el pop-up por htmx sin historial), las de los demás sin repetir la tuya, y para admins «Designar el siguiente libro» (pop-up: búsqueda en el catálogo, selector «¿Quién lo propone?» con los miembros, aviso de que se cierra la lectura actual). Sin libro actual: estado vacío (y botón de designar para admins).

- [ ] **Paso 1 (rojo):** tests de página: `/club` con un solo club muestra la lista (no redirige) y contiene «Crear un club» y «Unirme con un link»; etiqueta «Falta tu reseña» antes de reseñar y «Ya reseñaste» después; tu reseña aparece **una vez**; el no admin no ve «Designar» y su `POST` da 403; designar con proponente cambia la leyenda; vista desconocida ⇒ Leyendo; menú ⋯ tiene «Salir del club»; salir siendo el único miembro vuelve a `/club` y el club desaparece; unirse pegando un link.
- [ ] **Paso 2:** implementar rutas, plantillas y CSS (reutilizar `.tabs`, `.card`, `details.more`, `_review_sheet.html` y los atributos `hx-*` que ya existen). Verde. Commit.

---

### Tarea 8: Pestaña «Historial», agregar libro ya leído y reseña tardía

**Archivos:** Modificar `bookd/routes/clubs.py`; crear `_club_historial.html`, `_club_sheet_agregar.html`; modificar `_review_sheet.html` (aviso de reseña tardía); probar en `tests/test_club_pages.py`.

**Rutas:** `POST /club/{id}/historial` (`ol_id`, `propuesto_por`, `mes`, `anio`, `puntaje_{user_id}` por cada miembro, vacío = sin reseña; los puntajes llegan en medias estrellas 1–10) → `add_history_book`; solo admins. La reseña tardía usa la ruta de T7 con `libro={club_book_id}` de un libro no abierto.

**Pantalla:** lista de todos los libros del club, más reciente primero: portada, título, «Propuesto por X · designó Y» (sin «designó» si no se conoce), fecha, **promedio exacto** y «(n)» reseñas; etiquetas «Ya reseñaste» / «Falta tu reseña» (en libros no abiertos sin tu reseña, abre el pop-up) / «cargado a mano» (`is_history`). Para admins, «+ Agregar un libro ya leído» (pop-up del diseño: libro, proponente, mes y año, puntaje por miembro con las estrellas). El pop-up de reseña tardía muestra «Reseña tardía para {club}: queda solo en el club; no cambia tu reseña personal».

- [ ] **Paso 1 (rojo):** tests: la lista ordena por fecha y muestra promedios exactos; «Falta tu reseña» solo donde corresponde; agregar historia crea libro con etiqueta, reseñas por miembro y deja a quien no tiene puntaje con «Falta tu reseña»; tardía guarda y la etiqueta pasa a «Ya reseñaste», sin cambiar la estantería personal; segunda tardía ⇒ 403; no admin no ve el botón y `POST` ⇒ 403; mes/año inválidos ⇒ 400.
- [ ] **Paso 2:** implementar. Verde. Commit.

---

### Tarea 9: Pestañas «Miembros» y «Resumen»

**Archivos:** Modificar `bookd/routes/clubs.py`; crear `_club_miembros.html`, `_club_resumen.html`; probar en `tests/test_club_pages.py`.

**Rutas:** `POST /club/{id}/miembros/{user_id}/admin` (`valor=1|0`) → `set_admin`; `POST /club/{id}/miembros/{user_id}/sacar` → `remove_member`; ambas solo admins; errores de regla ⇒ 400 con mensaje; vuelven a `?vista=miembros`.

**Miembros:** por persona, nombre, `@usuario`, etiqueta «Admin», «N reseñas · propuso M libros» y el **promedio exacto que da**; para admins, al tocar a otra persona se abre su pop-up «Hacer admin / Quitar admin / Sacar del club»; link de invitación visible para **todos** los miembros. **Resumen:** cuatro totales (libros, reseñas, promedio del club, meses leyendo), «Más gustados», «Menos gustados» (con «Propuso X») y el cuadro por persona (`highlights`). Con pocos datos, estados vacíos amables (sin rankings hasta tener libros con 2 puntajes).

- [ ] **Paso 1 (rojo):** tests: miembros con promedios exactos y conteos; admin hace y quita admin; quitar al último admin ⇒ 400; sacar conserva reseñas en Resumen; no admin ⇒ 403 en ambas rutas y no ve las acciones; Resumen muestra `4.25` (no `4.3`), no incluye el libro abierto, y sin datos muestra el estado vacío.
- [ ] **Paso 2:** implementar. Verde. Commit.

---

### Tarea 10: Carga única de un club (módulo, migración 0009 y compose)

**Archivos:** Crear `bookd/club_history_load.py`, `alembic/versions/0009_load_club_history.py`; modificar `compose.prod.yaml`; probar en `tests/test_club_history_load.py`.

**Interfaces — produce:**
- `to_half_stars(score: float) -> int` — nota sobre 10 → `ceil` de la mitad hacia arriba, acotada a 1–10 (`7.5→8`, `2→2`, `3→3`, `8.5→9`, `9.5→10`, `0→1`, `10→10`).
- `load_club_history(db, data: dict) -> LoadReport` (`created_books`, `created_reviews`, `created_entries`, `skipped: list[str]`). Esquema del JSON: `{"club": str, "books": [{"catalog_id": str, "title": str, "author": str|None, "cover_url": str|None, "year": int|None, "session": "YYYY-MM-DD", "proposed_by": handle, "open": bool, "scores": {handle: float|None}}]}`. Reglas del diseño: busca el club por nombre (si no existe, no hace nada); reutiliza `Book` por `catalog_id` o lo crea; reutiliza el `ClubBook` del mismo libro o crea uno (`is_history=True`, `chosen_by_id=None`; el libro `open` es una ventana abierta normal); `ClubReview` de cada puntaje (reemplaza la existente); crea la lectura personal si falta (`state=read`, `read_at` = sesión a las 12:00 UTC, `imported=True`) y la actualiza **solo** si el libro es el abierto; handles inexistentes se omiten y quedan en `skipped`. **Idempotente.**
- Migración `0009`: lee la ruta de `CLUB_HISTORY_FILE` (por defecto `/private/club-history.json`); si el archivo no existe, **no hace nada**; si existe, importa `bookd.club_history_load` **dentro de la función** (nunca a nivel de módulo) y carga con la sesión de la migración. `downgrade` vacío (no deshace datos).
- `compose.prod.yaml`: servicio `app` monta `./private:/private:ro` (carpeta que el despliegue crea vacía si falta).

- [ ] **Paso 1 (rojo):** tests con datos **inventados**: conversión parametrizada; carga completa crea libros, `ClubBook`s, reseñas y lecturas esperadas; segunda corrida no duplica; el libro abierto actualiza la reseña personal existente y un libro histórico no; un usuario con lectura previa no la pierde; handle desconocido ⇒ `skipped`; club inexistente ⇒ no hace nada; la migración sin archivo es un no-op (correr `0008→0009` en una base descartable).
- [ ] **Paso 2:** implementar módulo, migración y volumen. Verde. Commit.

---

### Tarea 11: Pruebas de navegador, limpieza y lista de despliegue

**Archivos:** Modificar `e2e/tests/flows.spec.ts` (y la carga de datos de `scripts/reset_e2e_db.py` si hace falta); `README.md` (una línea sobre clubes).

- [ ] **Paso 1:** ajustar los 3 flujos de club existentes al nuevo diseño (lista siempre, pop-up de reseña, pestañas) y agregar: (a) dos admins: uno hace admin al otro y el segundo designa un libro con proponente; (b) agregar un libro al historial con puntajes y ver el promedio exacto en Historial y Resumen; (c) reseña tardía desde «Falta tu reseña» sin cambiar la estantería; (d) salir del club desde el menú ⋯ y la lista «Mis clubes»; (e) el «atrás» no cae en un pop-up del club.
- [ ] **Paso 2:** `uv run pytest -q`, `uv run ruff check .`, `uv run ruff format --check .`, e2e completos. Revisar capturas móviles (390 px) de las cuatro pestañas y los tres pop-ups, en claro y oscuro.
- [ ] **Paso 3 (despliegue, requiere OK del usuario):** (1) respaldo de la base en el VPS; (2) copiar el JSON de datos a `/home/deploy/bookd/private/club-history.json` (carpeta fuera de Git); (3) merge, etiqueta y despliegue; (4) verificar con consultas de solo lectura: libros del club, reseñas por miembro, promedios y lecturas creadas; (5) **borrar** el archivo del VPS y mi copia de trabajo; (6) designar el siguiente libro desde la app.
