# Clubes de Litterato: rediseño

Los borradores visuales fueron aprobados por el autor (no se publican).

## Intención
Hoy un club es un nombre, un admin fijo y un único libro actual que cada miembro reseña. Se quiere que sea la memoria de un grupo de lectura: quiénes son, qué leyeron, quién propuso cada libro, qué les gustó y qué no.

## Metas
- Lista de **miembros**, con varios **admins**.
- **Historial de libros** del club, con quién propuso y quién designó cada uno, y el promedio de cada libro.
- **Estadísticas básicas**, libros **más y menos gustados** y el **promedio que da cada miembro**.
- **Cargar historial**: libros que el club leyó antes de usar la app.
- Cada miembro puede **salir**; los admins pueden **sacar** a otros.

## No metas (por ahora)
Chat o comentarios, fechas límite, votaciones, notificaciones, que el club aparezca en Inicio, renombrar o borrar clubes a mano, transferir la propiedad (todos los admins son iguales).

## Reglas acordadas con el usuario
1. **Designar:** cualquier admin designa el libro actual y elige quién lo **propone** (cualquier miembro). Se guardan los dos datos: quién designó y quién propuso.
   - **Deshacer:** si se designó mal, un admin puede volver al libro anterior. Se borra el actual con sus reseñas del club (las personales quedan) y se reabre la ventana del anterior. Designar el anterior hace lo mismo.
2. **La ventana de lectura** de un libro empieza al designarlo y **se cierra solo cuando un admin designa el siguiente**. No hay botón de cerrar ni fecha límite.
3. **La reseña del club es propia del club** (no es la personal con una marca). Solo cuenta lo escrito **dentro de la ventana** del libro.
4. **Guardar en el club** también guarda la reseña personal. **Guardar la reseña personal de ese libro desde la página del libro** mientras la ventana está abierta también cuenta como la del club (en cada club que lo tenga abierto y del que seas miembro).
5. **Reseña tardía:** si no reseñaste un libro del club cuya ventana ya cerró (o un libro del historial), podés cargarla **solo desde la pantalla del club**. Es **independiente** de la personal: no la crea ni la cambia (como una relectura: cada lectura tiene la suya).
6. **Historial cargado a mano:** un admin agrega un libro ya leído con quién lo propuso, mes y año aproximados y, **opcionalmente, el puntaje en estrellas de cada miembro** (reseñas del club sin texto, cargadas por el admin en nombre de cada uno). A quien se le dejó sin puntaje puede cargar la suya como reseña tardía; a quien se le cargó, puede **cambiar la suya** después desde Historial (decisión mía: no la escribió él).
7. **Sin** botón «usar mi reseña de antes».

## Escala y promedios
- **Estrellas para todo:** el club usa las mismas 5 estrellas con medias estrellas que el resto de la app. Los datos que vienen de otras escalas (p. ej. 0 a 10 con medios puntos de una planilla) se convierten **dividiendo por 2 y redondeando a la media estrella más cercana, con el empate hacia arriba** (7,5 → 4★; 6,5 → 3,5★; 8,3 → 4★).
- **Promedios exactos (regla de toda la app, no solo de clubes):** un promedio que se muestra **como número** se muestra **sin redondear a la media estrella ni a un decimal**: hasta **2 decimales**, sin ceros sobrantes (4,5 · 4,25 · 4,33). Es el tope práctico: un tercio no se puede escribir exacto. Los **gráficos** (estrellas dibujadas) sí pueden redondear. Hoy `avg_stars` muestra 1 decimal (4,25 → 4,3); pasa a mostrar el exacto en: rating general del libro y de la estantería, y en el club (libros, miembros, resumen).
- **Cálculo:** los promedios se calculan sobre los valores originales, no sobre valores ya redondeados.

## Carga única del historial de un club (migración de datos)
Es un caso puntual de **un solo club**, no una función para usuarios. Ningún dato del club (nombres, handles, títulos, puntajes) vive en el repositorio, que es público.
- **Datos:** un archivo JSON **temporal fuera del repositorio** (se copia al servidor antes de desplegar, la migración lo lee si existe y, una vez verificada la carga, **se borra**). Si el archivo no existe (desarrollo, tests, otras instalaciones) la migración **no hace nada**. Es **idempotente**: volver a correrla no duplica.
- **Contenido del archivo** (lo prepara el autor, no el código): nombre del club; para cada libro, su id de catálogo ya resuelto, título, autor, portada, fecha de sesión, quién propuso y la nota sobre 10 de cada miembro (identificados por handle). La migración **no consulta servicios externos**.
- **Por cada libro y cada miembro:**
  1. **Lectura personal:** si el miembro ya tiene ese libro, se deja como está; si no, se **crea** como leída, con la fecha de la sesión y el puntaje convertido a estrellas.
  2. **Reseña del club:** se crea con el puntaje convertido. No hay vínculo entre la reseña del club y la lectura personal: si la persona ya tenía el libro en su estantería no se toca (salvo el libro abierto, donde se actualiza su puntaje), y si no lo tenía se crea como leído.
  3. **El archivo manda para la reseña del club:** reemplaza una reseña del club ya existente. Si el libro **sigue abierto**, también se actualiza la reseña personal, como cualquier guardado en el club.
- **Quién designó** no se conoce en el historial: queda **vacío** (`chosen_by_id` admite nulo) y se muestra solo «Propuesto por X». La fecha del libro es la de la sesión.
- **Conversión de escala:** `half_stars` = nota sobre 10 **redondeada hacia arriba**, acotada a 1–10 (7,5 → 8 = 4★).
- Miembros que no existan se omiten y quedan en el log. El mapeo libro por libro contra el catálogo se **revisa a mano** antes de migrar, porque los títulos de las lecturas importadas pueden estar en otro idioma.

## Fuera de la app (decidido)
- La **fecha de sesión** del club y la **rotación de quién propone** las manejan ellos; la app no las modela. «Quién propuso» es solo un dato que se anota al designar.

## Varios clubes por persona
Una persona puede estar en **más de un club**; el diseño parte de eso.
- **Pestaña Club:** **siempre** abre **«Mis clubes»**, incluso con un solo club (si abriera directo el club, no habría dónde crear uno o unirse a otro). Una tarjeta por club con el libro actual, «N de M reseñas» y una etiqueta **«Falta tu reseña» / «Ya reseñaste»**. Abajo, **«Crear un club»** y **«Unirme con un link»** (un campo donde pegar el link de invitación; abrir el link directamente también funciona, como hoy). Sin clubes, la misma pantalla con un texto de bienvenida. Dentro de cada club, una flecha **«‹ Mis clubes»** arriba a la izquierda.
- **Todo es por club:** miembros, admins, historial, promedios, rankings y reseñas son de cada club; ninguna estadística mezcla clubes.
- **Mismo libro en dos clubes a la vez:** guardar la reseña (desde cualquiera de los dos clubes o desde la página del libro) se refleja en los **dos** mientras sus ventanas estén abiertas (regla 4). Cada club conserva su propia copia, que se fija cuando su ventana cierra.
- **Migración:** hoy una entrada de estantería guarda un único `club_id`, así que lo existente se pasa a lo sumo a un club por reseña.

## Pantallas (ver borradores)
Club con cuatro pestañas, en este orden: **Leyendo · Historial · Miembros · Resumen**, más un menú de tres puntos arriba a la derecha.
- **Leyendo:** libro actual, quién propuso y quién designó, «N de M reseñas», tu reseña (una sola vez, arriba) y las de los demás. Admins: «Designar el siguiente libro».
- **Historial:** los libros del club, con portada, propuso/designó, fecha, promedio y cantidad de reseñas; etiquetas «Ya reseñaste», «Falta tu reseña» y «cargado a mano». Admins: «Agregar un libro ya leído».
- **Miembros:** nombre y @usuario, etiqueta Admin, reseñas, promedio que da, libros que propuso. Admins: tocar a una persona para hacer o quitar admin y para sacarla. Link de invitación.
- **Resumen:** libros, reseñas, promedio del club, meses leyendo; más gustados; menos gustados; cuadro por persona.
- **Tres puntos (cada miembro):** «Salir del club».
- **Pop-ups:** Designar libro, Agregar libro ya leído, y la reseña (la de siempre, con aviso en las tardías).

## Modelo de datos (propuesta)
- `club_members.is_admin` (reemplaza a `clubs.admin_id`, que se migra a un miembro admin).
- `club_books`: `proposed_by_id` (nullable), `chosen_by_id` (ya existe: quién designó), `is_history` y la fecha aproximada. La ventana está abierta si es el libro más reciente no histórico.
- Tabla nueva `club_reviews`: `club_book_id`, `user_id`, `half_stars`, `review`, `favorite`, `read_at`, `late`, `created_at`. Una por persona y libro del club.
- `shelf_entries.club_id` deja de usarse para esto.
- **Migración de datos:** las reseñas actuales con `club_id` pasan a `club_reviews` del libro del club que corresponda.

## Decisiones mías (a revisar)
- **Reseña fija:** si ya tenés reseña del club de un libro, no se edita después de cerrada la ventana. La tardía se puede cargar **una vez** y solo si no tenías.
- **Rankings y promedios cuentan solo libros con ventana cerrada** (y los del historial). El libro en curso aparece en Historial con su promedio parcial, pero no en Resumen. (En el borrador figuraba en «menos gustados»; se corrige.)
- **Promedio del club** = promedio de todas las reseñas con puntaje. **Promedio de un libro** = promedio de sus reseñas con puntaje. Un libro entra a los rankings con **al menos 2** puntajes. Más y menos gustados: hasta 3 cada uno, sin repetirse.
- **Salir o ser sacado:** tus reseñas **quedan** en el historial y las estadísticas, con tu nombre. Un club sin miembros se borra.
- **Último admin:** no puede salir ni quitarse el rol mientras haya otros miembros sin otro admin: primero hace admin a alguien.
- **Invitación:** el link lo ven todos los miembros, como en el borrador.
- **Reseña tardía** no crea entrada personal ni marca el libro como leído en tu estantería.
- **Fecha del historial:** mes y año; se guarda como el día 15 a las 12:00 UTC, solo para ordenar.

## Fuera de alcance / riesgos
- Dos clubes con el mismo libro abierto a la vez: se refleja en ambos (regla 4).
- Si alguien guarda la personal y **no es miembro** de ningún club con ese libro, no pasa nada.
- Cuidar que releer un libro no borre ni cambie reseñas de club (hoy sí ocurre).
