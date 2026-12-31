import { test, expect, Browser, Page } from '@playwright/test';

const run = Date.now().toString(36);

async function signIn(browser: Browser, name: string, extra: { userAgent?: string } = {}): Promise<Page> {
  const context = await browser.newContext({ viewport: { width: 390, height: 844 }, baseURL: 'http://127.0.0.1:8001', ...extra });
  const page = await context.newPage();
  await page.goto(`/test/login?email=${name.toLowerCase()}-${run}@example.com&name=${name}%20${run}`);
  await expect(page.getByRole('heading', { name: 'Inicio' })).toBeVisible();
  return page;
}

async function openBook(page: Page, query: string, title: string) {
  await page.getByRole('link', { name: /Buscar/ }).click();
  await page.getByPlaceholder(/Buscá un libro/).fill(query);
  await page.keyboard.press('Enter');
  await page.getByRole('link', { name: title }).click();
}

test('add a book to Quiero leer and see it on the profile', async ({ browser }) => {
  const ana = await signIn(browser, 'Ana');
  await openBook(ana, 'rayuela', 'Rayuela');
  await ana.getByRole('button', { name: 'Quiero leer' }).click();
  await expect(ana.getByRole('button', { name: 'Quiero leer' })).toHaveAttribute('aria-pressed', 'true');
  await ana.getByRole('link', { name: /Perfil/ }).click();
  await ana.getByRole('link', { name: 'Quiero leer' }).click();
  await expect(ana.getByRole('img', { name: 'Rayuela' }).or(ana.getByText('Rayuela'))).toBeVisible();
});

test('finish, rate 4.5 and review; a follower sees it in Inicio', async ({ browser }) => {
  const ana = await signIn(browser, 'Ana');
  const leo = await signIn(browser, 'Leo');
  // Leo follows Ana from the search page.
  await leo.getByRole('link', { name: /Buscar/ }).click();
  await leo.getByPlaceholder(/Buscá un libro/).fill(`ana ${run}`);
  await leo.keyboard.press('Enter');
  await leo.getByRole('link', { name: 'Ana', exact: true }).click();
  await leo.getByRole('button', { name: 'Seguir', exact: true }).click();
  await expect(leo.getByRole('button', { name: 'Dejar de seguir' })).toBeVisible();
  // Ana finishes a book.
  await openBook(ana, 'pedro', 'Pedro Páramo');
  await ana.getByRole('button', { name: 'Leído' }).click();
  await ana.locator('label[for="hs9"]').click();
  await ana.getByRole('textbox', { name: /Reseña/ }).fill('Una joya');
  await ana.getByRole('button', { name: 'Guardar' }).click();
  // Leo sees it.
  await leo.getByRole('link', { name: /Inicio/ }).click();
  await expect(leo.getByText('terminó')).toBeVisible();
  await leo.getByRole('link', { name: 'Pedro Páramo', exact: true }).click();
  await expect(leo.getByText('★★★★½')).toBeVisible();
  await expect(leo.getByText('Una joya')).toBeVisible();
});

test('follow and unfollow from search', async ({ browser }) => {
  await signIn(browser, 'Bea');
  const ceci = await signIn(browser, 'Ceci');
  await ceci.getByRole('link', { name: /Buscar/ }).click();
  await ceci.getByPlaceholder(/Buscá un libro/).fill(`bea ${run}`);
  await ceci.keyboard.press('Enter');
  await ceci.getByRole('link', { name: 'Bea', exact: true }).click();
  await ceci.getByRole('button', { name: 'Seguir', exact: true }).click();
  await expect(ceci.getByRole('button', { name: 'Dejar de seguir' })).toBeVisible();
  await ceci.getByRole('button', { name: 'Dejar de seguir' }).click();
  await expect(ceci.getByRole('button', { name: 'Seguir', exact: true })).toBeVisible();
});

test('club: admin creates, member joins by link, both review, progress shows 2 de 2', async ({ browser }) => {
  const admin = await signIn(browser, 'Dani');
  const member = await signIn(browser, 'Eli');
  await admin.getByRole('link', { name: /Club/ }).click();
  await admin.getByPlaceholder('Nombre del club').fill(`Jueves ${run}`);
  await admin.getByRole('button', { name: 'Crear un club' }).click();
  await admin.getByRole('link', { name: 'Designar el siguiente libro' }).click();
  await admin.getByPlaceholder('Buscá el libro').fill('cien');
  await admin.keyboard.press('Enter');
  await admin.getByRole('link', { name: /Cien años de soledad/ }).click();
  await admin.getByRole('button', { name: 'Designar', exact: true }).click();
  await expect(admin.getByText('0 de 1 reseñas')).toBeVisible();
  await admin.getByRole('link', { name: 'Miembros' }).click();
  const link = await admin.getByRole('textbox', { name: 'Link de invitación' }).inputValue();
  await member.goto(link);
  await expect(member.getByRole('heading', { name: `Jueves ${run}` })).toBeVisible();
  await expect(member.getByText('0 de 2 reseñas')).toBeVisible();
  await member.getByRole('link', { name: 'Escribir mi reseña' }).click();
  await member.locator('label[for="hs8"]').click();
  await member.getByLabel('Reseña (opcional)').fill('Muy bueno');
  await member.getByRole('button', { name: 'Guardar' }).click();
  await expect(member.getByText('Muy bueno').first()).toBeVisible();
  await admin.getByRole('link', { name: 'Leyendo' }).click();
  await admin.getByRole('link', { name: 'Escribir mi reseña' }).click();
  await admin.locator('label[for="hs10"]').click();
  await admin.getByRole('button', { name: 'Guardar' }).click();
  await expect(admin.getByText('2 de 2 reseñas')).toBeVisible();
});

test('a club member who is not the admin does not see "Designar el siguiente libro"', async ({ browser }) => {
  const admin = await signIn(browser, 'Fede');
  const member = await signIn(browser, 'Gabi');
  await admin.getByRole('link', { name: /Club/ }).click();
  await admin.getByPlaceholder('Nombre del club').fill(`Viernes ${run}`);
  await admin.getByRole('button', { name: 'Crear un club' }).click();
  await expect(admin.getByRole('link', { name: 'Designar el siguiente libro' })).toBeVisible();
  await admin.getByRole('link', { name: 'Miembros' }).click();
  const link = await admin.getByRole('textbox', { name: 'Link de invitación' }).inputValue();
  await member.goto(link);
  await expect(member.getByRole('heading', { name: `Viernes ${run}` })).toBeVisible();
  await expect(member.getByRole('link', { name: 'Designar el siguiente libro' })).toHaveCount(0);
});

test('theme switch persists across reloads and auto clears it', async ({ browser }) => {
  const ana = await signIn(browser, 'Tema');
  await ana.getByRole('link', { name: /Perfil/ }).click();
  await ana.getByRole('button', { name: 'Ajustes' }).click();
  await ana.getByRole('button', { name: 'Oscuro' }).click();
  await expect(ana.locator('html')).toHaveAttribute('data-theme', 'dark');
  await ana.reload();
  await expect(ana.locator('html')).toHaveAttribute('data-theme', 'dark');
  await ana.getByRole('button', { name: 'Ajustes' }).click();
  await ana.getByRole('button', { name: 'Auto' }).click();
  await expect(ana.locator('html')).not.toHaveAttribute('data-theme', /.+/);
});

test('re-read: second read keeps the first one in the history', async ({ browser }) => {
  const ana = await signIn(browser, 'Relee');
  await openBook(ana, 'cien', 'Cien años de soledad');
  await ana.getByRole('button', { name: 'Leído' }).click();
  await ana.locator('label[for="hs8"]').click();
  await ana.getByRole('textbox', { name: /Reseña/ }).fill('Primera lectura');
  await ana.getByRole('button', { name: 'Guardar' }).click();
  await expect(ana.getByText('Primera lectura')).toBeVisible();
  await ana.getByRole('link', { name: 'Registrar otra lectura' }).click();
  await expect(ana.getByLabel('Es una relectura')).toBeChecked();
  await ana.locator('label[for="hs10"]').click();
  await ana.getByRole('textbox', { name: /Reseña/ }).fill('Segunda lectura');
  await ana.getByRole('button', { name: 'Guardar' }).click();
  await expect(ana.getByText('Leído 2 veces')).toBeVisible();
  await expect(ana.getByText('Segunda lectura')).toBeVisible();
  await expect(ana.getByText('Lecturas anteriores')).toBeVisible();
  await expect(ana.getByText('Primera lectura')).toBeVisible();
});

test('Goodreads import: loads in the background, stays out of the feed, inbox links the leftovers', async ({ browser }) => {
  const impo = await signIn(browser, 'Impo');
  const fan = await signIn(browser, 'Fan');
  await fan.getByRole('link', { name: /Buscar/ }).click();
  await fan.getByPlaceholder(/Buscá un libro/).fill(`impo ${run}`);
  await fan.keyboard.press('Enter');
  await fan.getByRole('link', { name: 'Impo', exact: true }).click();
  await fan.getByRole('button', { name: 'Seguir', exact: true }).click();
  await expect(fan.getByRole('button', { name: 'Dejar de seguir' })).toBeVisible();

  await impo.getByRole('link', { name: /Perfil/ }).click();
  await impo.getByRole('button', { name: 'Ajustes' }).click();
  await impo.getByRole('menuitem', { name: /Importar desde Goodreads/ }).click();
  await impo.locator('input[type=file]').setInputFiles('fixtures/goodreads.csv');
  await impo.getByRole('button', { name: 'Importar' }).click();
  await expect(impo.getByRole('heading', { name: 'Listo' })).toBeVisible({ timeout: 30_000 });
  await expect(impo.getByText('1 libro para vincular')).toBeVisible();

  // The imported read book shows on the shelf with its rating bar.
  await impo.getByRole('link', { name: 'Ver mi estantería' }).click();
  await expect(impo.getByText('★★★★★')).toBeVisible();

  // Followers see nothing new.
  await fan.getByRole('link', { name: /Inicio/ }).click();
  await expect(fan.getByText(/Acá vas a ver lo que leen/)).toBeVisible();

  // The inbox: link the unmatched book to a catalog book.
  await impo.getByRole('link', { name: /por vincular/ }).click();
  await expect(impo.getByText('Libro inexistente de prueba')).toBeVisible();
  await impo.getByLabel('Buscar en el catálogo').fill('pedro');
  await impo.keyboard.press('Enter');
  await impo.getByRole('button', { name: 'Vincular' }).click();
  await expect(impo.getByText('No tenés libros por vincular')).toBeVisible();
  await impo.goto('/perfil?estado=want');
  await expect(impo.getByRole('img', { name: 'Pedro Páramo' }).or(impo.getByText('Pedro Páramo'))).toBeVisible();
});

test('sort and filter the Leídos shelf without reloading', async ({ browser }) => {
  const ana = await signIn(browser, 'Dora');
  for (const [query, title] of [['rayuela', 'Rayuela'], ['pedro', 'Pedro Páramo'], ['cien', 'Cien años de soledad']]) {
    await openBook(ana, query, title);
    await ana.getByRole('button', { name: 'Leído' }).click();
    await expect(ana.getByRole('button', { name: 'Leído' })).toHaveAttribute('aria-pressed', 'true');
    if (title === 'Rayuela') {
      await ana.locator('label[for="hs10"]').click();
      await ana.getByRole('button', { name: 'Guardar' }).click();
    } else {
      await ana.getByRole('link', { name: 'Cerrar' }).click();
    }
  }
  await ana.getByRole('link', { name: /Perfil/ }).click();
  await ana.getByRole('link', { name: 'Leídos' }).click();
  const tiles = ana.locator('.tile');
  await expect(tiles).toHaveCount(3);
  // Sort A-Z: Cien, Pedro, Rayuela.
  await ana.getByText('Ordenar', { exact: false }).first().click();
  await ana.getByLabel('Título A-Z').check();
  await expect(ana).toHaveURL(/orden=titulo/);
  await expect(tiles.first()).toContainText('Cien años de soledad');
  // Filter by rating: only Rayuela, with a counter.
  await ana.locator('summary', { hasText: 'Filtrar' }).click();
  await ana.locator('select[name="puntaje"]').selectOption('5');
  await expect(tiles).toHaveCount(1);
  await expect(tiles.first()).toContainText('Rayuela');
  await expect(ana.getByText('1 de 3')).toBeVisible();
  // Clear, then text search.
  await ana.locator('h1').click(); // tapping outside closes the menu
  await ana.getByRole('link', { name: 'Limpiar filtros' }).click();
  await expect(tiles).toHaveCount(3);
  await ana.locator('summary', { hasText: 'Filtrar' }).click();
  await ana.getByRole('searchbox', { name: /Buscar en la estantería/ }).fill('pedro');
  await expect(tiles).toHaveCount(1);
  await expect(tiles.first()).toContainText('Pedro Páramo');
  await ana.getByRole('searchbox', { name: /Buscar en la estantería/ }).fill('zzzz');
  await expect(ana.getByText('Ningún libro coincide')).toBeVisible();
});

test('back button, heart next to the stars, and general rating with the number of users', async ({ browser }) => {
  const eva = await signIn(browser, 'Eva');
  await openBook(eva, 'rayuela', 'Rayuela');
  // No standalone heart button: it lives in the rating sheet.
  await eva.getByRole('button', { name: 'Leído' }).click();
  await eva.locator('label[for="hs10"]').click();
  await eva.getByText('Favorito').click();
  await eva.getByRole('button', { name: 'Guardar' }).click();
  await expect(eva.locator('.general-rating')).toContainText(/★ \d(,\d+)? \(\d+\)/);
  await expect(eva.locator('.fav-mark')).toBeVisible();
  // A second, non-favorite book so the shelf has something to filter out.
  await openBook(eva, 'pedro', 'Pedro Páramo');
  await eva.getByRole('button', { name: 'Leído' }).click();
  await eva.getByRole('link', { name: 'Cerrar' }).click();
  await eva.getByRole('link', { name: /Perfil/ }).click();
  await eva.getByRole('link', { name: 'Leídos' }).click();
  await expect(eva.locator('.tile .rate .fav-inline')).toHaveCount(1);
  // The controls are two collapsed menus; the badge counts active filters.
  await expect(eva.locator('.pop').first()).toBeHidden();
  await eva.locator('summary', { hasText: 'Filtrar' }).click();
  await eva.getByLabel('Solo favoritos').check();
  await expect(eva).toHaveURL(/favoritos=1/);
  await expect(eva.locator('.tile')).toHaveCount(1);
  await expect(eva.locator('[data-filter-badge]')).toHaveText('1');
  // Back button returns to the previous page.
  await eva.locator('h1').click(); // tapping outside closes the menu
  await eva.locator('.tile').first().click();
  await eva.getByRole('link', { name: 'Volver' }).click();
  await expect(eva.getByRole('link', { name: 'Leídos' })).toBeVisible();
});

test('browse profiles through Siguiendo and Seguidores', async ({ browser }) => {
  await signIn(browser, 'Fran');
  const gus = await signIn(browser, 'Gus');
  await gus.getByRole('link', { name: /Buscar/ }).click();
  await gus.getByPlaceholder(/Buscá un libro/).fill(`fran ${run}`);
  await gus.keyboard.press('Enter');
  await gus.getByRole('link', { name: 'Fran', exact: true }).click();
  await gus.getByRole('button', { name: 'Seguir', exact: true }).click();
  await expect(gus.getByRole('button', { name: 'Dejar de seguir' })).toBeVisible();
  // Gus: my profile -> Siguiendo -> Fran's profile -> Seguidores shows Gus.
  await gus.getByRole('link', { name: /Perfil/ }).click();
  await gus.getByRole('link', { name: /siguiendo/ }).click();
  await expect(gus.getByRole('heading', { name: 'Siguiendo' })).toBeVisible();
  await gus.getByRole('link', { name: /^Fran/ }).click();
  await expect(gus.getByRole('heading', { name: 'Fran', exact: true })).toBeVisible();
  await gus.getByRole('link', { name: /seguidor/ }).click();
  await expect(gus.getByRole('heading', { name: 'Seguidores' })).toBeVisible();
  await expect(gus.getByRole('link', { name: /^Gus/ })).toBeVisible();
  await gus.getByRole('link', { name: 'Volver' }).click();
  await expect(gus.getByRole('heading', { name: 'Fran', exact: true })).toBeVisible();
});

test('usernames: pick one, get found by @user, and an invalid one is refused', async ({ browser }) => {
  const mia = await signIn(browser, 'Mia');
  const seeker = await signIn(browser, 'Seeker');
  await mia.getByRole('link', { name: /Perfil/ }).click();
  await mia.getByRole('button', { name: 'Ajustes' }).click();
  await mia.getByRole('menuitem', { name: 'Cambiar usuario' }).click();
  await mia.getByLabel('Usuario').fill('x');
  await mia.getByRole('button', { name: 'Guardar' }).click();
  await expect(mia.getByRole('alert')).toContainText('3 a 20');
  await mia.getByLabel('Usuario').fill(`@Mia_${run}`);
  await mia.getByRole('button', { name: 'Guardar' }).click();
  await expect(mia.getByText(`@mia_${run}`)).toBeVisible();

  await seeker.getByRole('link', { name: /Buscar/ }).click();
  await seeker.getByPlaceholder(/Buscá un libro/).fill(`@mia_${run}`);
  await seeker.keyboard.press('Enter');
  await expect(seeker.getByText(`@mia_${run}`)).toBeVisible();
  await seeker.getByRole('link', { name: 'Mia', exact: true }).click();
  await expect(seeker).toHaveURL(new RegExp(`/u/mia_${run}$`));
});

test('Diario tab: reads grouped by month with day, cover row and stars', async ({ browser }) => {
  const ines = await signIn(browser, 'Olga');
  await openBook(ines, 'rayuela', 'Rayuela');
  await ines.getByRole('button', { name: 'Leído' }).click();
  await ines.locator('label[for="hs9"]').click();
  await ines.getByRole('button', { name: 'Guardar' }).click();
  await ines.getByRole('link', { name: /Perfil/ }).click();
  await ines.getByRole('link', { name: 'Diario' }).click();
  await expect(ines).toHaveURL(/estado=diario/);
  await expect(ines.locator('.diary-month')).toHaveCount(1);
  const row = ines.locator('.diary-row').first();
  await expect(row).toContainText('Rayuela');
  await expect(row).toContainText('★★★★½');
  await expect(row.locator('.day')).toHaveText(/^\d{1,2}$/);
  await row.click();
  await expect(ines.getByRole('heading', { name: 'Rayuela' })).toBeVisible();
});

/** What Chromium does when the app is installable: a one-off event carrying prompt(). */
async function offerInstallPrompt(page: Page) {
  await page.evaluate(() => {
    const e = new Event('beforeinstallprompt') as Event & { prompt: () => Promise<void> };
    e.prompt = async () => {
      (window as unknown as { __installPrompted: boolean }).__installPrompted = true;
    };
    window.dispatchEvent(e);
  });
}

test('install: nothing is offered until the browser says the app is installable', async ({ browser }) => {
  const ines = await signIn(browser, 'Ines');
  await expect(ines.locator('[data-install-banner]')).toBeHidden();
  await ines.getByRole('link', { name: /Perfil/ }).click();
  await expect(ines.getByRole('menuitem', { name: 'Instalar la app' })).toBeHidden();
});

test('install: the banner on the first login installs through the browser prompt', async ({ browser }) => {
  const ines = await signIn(browser, 'Ines');
  await offerInstallPrompt(ines);
  await expect(ines.getByText('Tené Litterato a un toque')).toBeVisible();
  await ines.getByRole('button', { name: 'Instalar', exact: true }).click();
  await expect.poll(() => ines.evaluate(() => (window as any).__installPrompted)).toBe(true);
  await expect(ines.locator('[data-install-banner]')).toBeHidden();
});

test('install: dismissing is remembered and Perfil still offers the install', async ({ browser }) => {
  const ines = await signIn(browser, 'Ines');
  await offerInstallPrompt(ines);
  await ines.getByRole('button', { name: 'Cerrar' }).click();
  await expect(ines.locator('[data-install-banner]')).toBeHidden();
  await ines.reload();
  await offerInstallPrompt(ines);
  await expect(ines.locator('[data-install-banner]')).toBeHidden();
  await ines.getByRole('link', { name: /Perfil/ }).click();
  await offerInstallPrompt(ines);
  await ines.getByRole('button', { name: 'Ajustes' }).click();
  await ines.getByRole('menuitem', { name: 'Instalar la app' }).click();
  await expect.poll(() => ines.evaluate(() => (window as any).__installPrompted)).toBe(true);
});

test('install: iPhone Safari shows the Add to Home Screen steps', async ({ browser }) => {
  const ines = await signIn(browser, 'Ines', {
    userAgent:
      'Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1',
  });
  await expect(ines.getByText('Tené Litterato a un toque')).toBeVisible();
  await ines.getByRole('button', { name: 'Instalar', exact: true }).click();
  await expect(ines.getByRole('dialog')).toContainText('Agregar a pantalla de inicio');
  await ines.getByRole('button', { name: 'Listo' }).click();
  await expect(ines.getByRole('dialog')).toHaveCount(0);
  await expect(ines.getByText('Tené Litterato a un toque')).toBeVisible();
  await ines.getByRole('button', { name: 'Cerrar' }).click();
  await expect(ines.locator('[data-install-banner]')).toBeHidden();
});

test('club review uses the same sheet: finish date in Spanish order, heart, and no back-button trap', async ({ browser }) => {
  const admin = await signIn(browser, 'Gala');
  await admin.getByRole('link', { name: /Club/ }).click();
  await admin.getByPlaceholder('Nombre del club').fill(`Viernes ${run}`);
  await admin.getByRole('button', { name: 'Crear un club' }).click();
  await admin.getByRole('link', { name: 'Designar el siguiente libro' }).click();
  await admin.getByPlaceholder('Buscá el libro').fill('cien');
  await admin.keyboard.press('Enter');
  await admin.getByRole('link', { name: /Cien años de soledad/ }).click();
  await admin.getByRole('button', { name: 'Designar', exact: true }).click();
  const clubUrl = admin.url();
  await admin.getByRole('link', { name: 'Escribir mi reseña' }).click();
  await expect(admin.locator('input[type=date]')).toHaveCount(0);
  await admin.locator('select[name=dia]').selectOption('5');
  await admin.locator('select[name=mes]').selectOption('1');
  await admin.locator('select[name=anio]').selectOption('2025');
  await admin.locator('label[for="hs9"]').click();
  await admin.getByText('Favorito').click();
  await admin.getByRole('button', { name: 'Guardar' }).click();
  await expect(admin.getByText('1 de 1 reseñas')).toBeVisible();
  await expect(admin.getByText('Terminado el 5 ene 2025')).toBeVisible();
  expect(admin.url()).toBe(clubUrl);
  await admin.getByRole('link', { name: 'Editar mi reseña' }).click();
  await expect(admin.locator('select[name=mes]')).toHaveValue('1');
  await admin.getByRole('button', { name: 'Guardar' }).click();
  await admin.goBack(); // lands on the previous page, not on the sheet
  await expect(admin.getByRole('heading', { name: 'Reseña de' })).toHaveCount(0);
  await expect(admin.locator('.sheet')).toHaveCount(0);
  expect(admin.url()).not.toContain('hoja=');
});

test('club: a second admin, history with scores, a late review and leaving', async ({ browser }) => {
  const boss = await signIn(browser, 'Hugo');
  const friend = await signIn(browser, 'Iris');
  await boss.getByRole('link', { name: /Club/ }).click();
  await boss.getByPlaceholder('Nombre del club').fill(`Sábados ${run}`);
  await boss.getByRole('button', { name: 'Crear un club' }).click();
  await boss.getByRole('link', { name: 'Miembros' }).click();
  await friend.goto(await boss.getByRole('textbox', { name: 'Link de invitación' }).inputValue());
  await expect(friend.getByRole('link', { name: 'Designar el siguiente libro' })).toHaveCount(0);

  // The boss makes the friend an admin from the members tab.
  await boss.reload();
  await boss.getByRole('button', { name: /Administrar a Iris/ }).or(boss.getByRole('link', { name: /Administrar a Iris/ })).click();
  await boss.getByRole('button', { name: 'Hacer admin' }).click();
  await expect(boss.locator('.tag', { hasText: /^Admin$/ })).toHaveCount(2);
  await friend.reload();
  await expect(friend.getByRole('link', { name: 'Designar el siguiente libro' })).toBeVisible();

  // The friend loads a book the club already read, scoring the boss on their behalf.
  await friend.getByRole('link', { name: 'Historial' }).click();
  await friend.getByRole('link', { name: '+ Agregar un libro ya leído' }).click();
  await friend.getByPlaceholder('Buscá el libro').fill('rayuela');
  await friend.keyboard.press('Enter');
  await friend.getByRole('link', { name: /Rayuela/ }).click();
  await friend.getByLabel(/Puntaje de Hugo/).selectOption('9');
  await friend.getByLabel(/Puntaje de Iris/).selectOption('8');
  await friend.getByRole('button', { name: 'Agregar al historial' }).click();
  await expect(friend.getByText('★ 4,25')).toBeVisible();
  await expect(friend.getByText('cargado a mano')).toBeVisible();
  await friend.getByRole('link', { name: 'Resumen' }).click();
  await expect(friend.getByText('4,25').first()).toBeVisible();

  // A member who was left without a score adds a late review: it stays out of the shelf.
  const late = await signIn(browser, 'Jana');
  await boss.getByRole('link', { name: 'Miembros' }).click();
  await late.goto(await boss.getByRole('textbox', { name: 'Link de invitación' }).inputValue());
  await late.getByRole('link', { name: 'Historial' }).click();
  await late.getByRole('link', { name: 'Falta tu reseña' }).click();
  await expect(late.getByText('no cambia tu reseña personal')).toBeVisible();
  await late.locator('label[for="hs7"]').click();
  await late.getByRole('button', { name: 'Guardar' }).click();
  await expect(late.getByText('Ya reseñaste')).toBeVisible();
  await expect(late.getByText('Falta tu reseña')).toHaveCount(0);

  // Leaving from the three-dot menu returns to the list of clubs.
  late.on('dialog', (dialog) => dialog.accept());
  await late.getByRole('button', { name: 'Más opciones del club' }).click();
  await late.getByRole('menuitem', { name: 'Salir del club' }).click();
  await expect(late.getByRole('heading', { name: 'Mis clubes' })).toBeVisible();
  await expect(late.getByText(`Sábados ${run}`)).toHaveCount(0);
});

test('a refused action inside a sheet shows the error page instead of doing nothing', async ({ browser }) => {
  const ana = await signIn(browser, 'Nora');
  await ana.getByRole('link', { name: /Club/ }).click();
  await ana.getByPlaceholder('Nombre del club').fill(`Errores ${run}`);
  await ana.getByRole('button', { name: 'Crear un club' }).click();
  await ana.getByRole('link', { name: 'Designar el siguiente libro' }).click();
  await ana.getByPlaceholder('Buscá el libro').fill('cien');
  await ana.keyboard.press('Enter');
  await ana.getByRole('link', { name: /Cien años de soledad/ }).click();
  await ana.route('**/designar', (route) => route.fulfill({
    status: 503, contentType: 'text/html',
    body: '<!doctype html><html><body><main><h1>No pudimos cargar el libro ahora</h1></main></body></html>',
  }));
  await ana.getByRole('button', { name: 'Designar', exact: true }).click();
  await expect(ana.getByRole('heading', { name: 'No pudimos cargar el libro ahora' })).toBeVisible();
});

test('back button is not trapped by the review sheet on the book page', async ({ browser }) => {
  const ines = await signIn(browser, 'Lola');
  await openBook(ines, 'rayuela', 'Rayuela');
  const bookUrl = ines.url();
  await ines.getByRole('button', { name: 'Leído' }).click();
  await ines.locator('label[for="hs8"]').click();
  await ines.getByRole('button', { name: 'Guardar' }).click();
  await ines.getByRole('link', { name: 'Editar reseña' }).click();
  await expect(ines.locator('.sheet')).toBeVisible();
  await ines.getByRole('button', { name: 'Guardar' }).click();
  await expect(ines.locator('.sheet')).toHaveCount(0);
  await ines.getByRole('link', { name: 'Editar reseña' }).click();
  await ines.getByRole('link', { name: 'Cerrar' }).click();
  await expect(ines.locator('.sheet')).toHaveCount(0);
  await ready(ines);
  ines.once('dialog', (dialog) => dialog.accept());
  await ines.getByRole('button', { name: 'Quitar de mi estantería' }).click();
  await expect(ines.getByRole('button', { name: 'Quitar de mi estantería' })).toHaveCount(0);
  expect(ines.url()).toBe(bookUrl);
  await ines.goBack();
  await expect(ines.getByPlaceholder(/Buscá un libro/)).toBeVisible();
  expect(ines.url()).toContain('/buscar');
});

test('the settings menu opens from the three dots and closes on outside tap, Escape and choosing', async ({ browser }) => {
  const ana = await signIn(browser, 'Ajustes');
  await ana.getByRole('link', { name: /Perfil/ }).click();
  const menu = ana.locator('details.more');
  await expect(ana.getByRole('menuitem', { name: 'Importar desde Goodreads' })).toBeHidden();
  await ana.getByRole('button', { name: 'Ajustes' }).click();
  for (const name of ['Cambiar usuario', 'Importar desde Goodreads']) {
    await expect(ana.getByRole('menuitem', { name })).toBeVisible();
  }
  await expect(ana.getByRole('menuitem', { name: 'Cerrar sesión' })).toBeVisible();
  await expect(ana.getByRole('button', { name: 'Oscuro' })).toBeVisible();
  await ana.keyboard.press('Escape');
  await expect(menu).not.toHaveAttribute('open', '');
  await ana.getByRole('button', { name: 'Ajustes' }).click();
  await ana.mouse.click(4, 350); // empty margin outside the menu
  await expect(menu).not.toHaveAttribute('open', '');
  // other people's profiles have no settings
  const other = await signIn(browser, 'Otra');
  await other.getByRole('link', { name: /Buscar/ }).click();
  await other.getByPlaceholder(/Buscá un libro/).fill('Ajustes');
  await other.keyboard.press('Enter');
  await other.getByRole('link', { name: 'Ajustes' }).click();
  await expect(other.getByRole('heading', { level: 1, name: 'Ajustes' })).toBeVisible();
  await expect(other.locator('details.more')).toHaveCount(0);
});

test('search shows a spinner while the results are on their way', async ({ browser }) => {
  const ines = await signIn(browser, 'Sofi');
  await ines.getByRole('link', { name: /Buscar/ }).click();
  await expect(ines.locator('.search .spinner')).toBeHidden();
  // The page is replaced as soon as the answer arrives, so note what it looked like at submit time.
  await ines.evaluate(() => {
    document.querySelector('[data-search-form]')!.addEventListener('submit', () => {
      setTimeout(() => {
        const spinner = document.querySelector('.search .spinner') as HTMLElement;
        sessionStorage.setItem('spinner', getComputedStyle(spinner).display);
        sessionStorage.setItem('dimmed', document.body.classList.contains('searching') ? 'y' : 'n');
      }, 0);
    });
  });
  await ines.getByPlaceholder(/Buscá un libro/).fill('rayuela');
  await ines.keyboard.press('Enter');
  await expect(ines.getByRole('link', { name: 'Rayuela' }).first()).toBeVisible();
  expect(await ines.evaluate(() => sessionStorage.getItem('spinner'))).toBe('block');
  expect(await ines.evaluate(() => sessionStorage.getItem('dimmed'))).toBe('y');
  await expect(ines.locator('.search .spinner')).toBeHidden();
});

// htmx wires up what it swaps in a moment after showing it: acting before that reloads the page.
async function ready(page: Page) {
  await page.waitForFunction(() => !document.querySelector('.htmx-added, .htmx-settling, .htmx-request'));
}

async function clubPicker(page: Page) {
  await page.getByRole('link', { name: /Club/ }).click();
  await page.getByPlaceholder('Nombre del club').fill(`Picker ${run}`);
  await page.getByRole('button', { name: 'Crear un club' }).click();
  await page.getByRole('link', { name: 'Designar el siguiente libro' }).click();
  await expect(page.getByPlaceholder('Buscá el libro')).toBeVisible();
  await ready(page);
  return page.getByPlaceholder('Buscá el libro');
}

async function designate(page: Page, query: string, title: RegExp) {
  await page.getByRole('link', { name: 'Designar el siguiente libro' }).click();
  await expect(page.getByPlaceholder('Buscá el libro')).toBeVisible();
  await ready(page);
  await page.getByPlaceholder('Buscá el libro').fill(query);
  await page.keyboard.press('Enter');
  await page.getByRole('link', { name: title }).click();
  await expect(page.getByRole('button', { name: 'Designar', exact: true })).toBeVisible();
  await ready(page);
  await page.getByRole('button', { name: 'Designar', exact: true }).click();
}

test('club picker: shows that it is searching, then saving, and says when offline', async ({ browser }) => {
  const page = await signIn(browser, 'Olga');
  const box = await clubPicker(page);
  await box.fill('!lento');
  await box.press('Enter');
  await expect(page.getByRole('status', { name: 'Buscando…' })).toBeVisible();
  await page.getByRole('link', { name: /Rayuela/ }).click();
  let release = () => {};
  const held = new Promise<void>((resolve) => { release = resolve; });
  await page.route('**/designar', async (route) => { await held; await route.continue(); });
  const button = page.getByRole('button', { name: 'Designar', exact: true });
  await button.click();
  await expect(button).toBeDisabled();
  release();
  await expect(page.locator('.sheet')).toHaveCount(0);
  await page.getByRole('link', { name: 'Designar el siguiente libro' }).click();
  await expect(page.getByPlaceholder('Buscá el libro')).toBeVisible();
  await ready(page);
  await page.context().setOffline(true);
  await page.getByPlaceholder('Buscá el libro').fill('cien');
  await page.keyboard.press('Enter');
  await expect(page.getByText('Sin conexión. Revisá internet y probá de nuevo.')).toBeVisible();
});

test('club: a wrong book can be undone, and the change asks first', async ({ browser }) => {
  const page = await signIn(browser, 'Uma');
  await clubPicker(page);
  await page.getByRole('link', { name: 'Cerrar' }).click();
  await designate(page, 'rayuela', /Rayuela/);
  await expect(page.locator('.sheet')).toHaveCount(0);
  const questions: string[] = [];
  page.on('dialog', (dialog) => { questions.push(dialog.message()); dialog.accept(); });
  await designate(page, 'pedro', /Pedro Páramo/);
  await expect(page.locator('.sheet')).toHaveCount(0);
  await ready(page);
  await page.getByRole('button', { name: 'Deshacer: volver a “Rayuela”' }).click();
  await expect(page.getByRole('button', { name: /Deshacer/ })).toHaveCount(0);
  await expect(page.getByText('Rayuela').first()).toBeVisible();
  expect(questions).toEqual([
    'Se cierra “Rayuela” y se abre “Pedro Páramo”. ¿Seguimos?',
    '¿Sacar “Pedro Páramo” y volver a “Rayuela”? Las reseñas del club de “Pedro Páramo” se borran.',
  ]);
});

test('removing a book from the shelf asks first', async ({ browser }) => {
  const page = await signIn(browser, 'Quita');
  await openBook(page, 'rayuela', 'Rayuela');
  await page.getByRole('button', { name: 'Quiero leer' }).click();
  const remove = page.getByRole('button', { name: 'Quitar de mi estantería' });
  await expect(remove).toBeVisible();
  await ready(page);
  page.once('dialog', (dialog) => dialog.dismiss());
  await remove.click();
  await expect(page.getByRole('button', { name: 'Quiero leer' })).toHaveAttribute('aria-pressed', 'true');
  page.once('dialog', (dialog) => dialog.accept());
  await remove.click();
  await expect(remove).toHaveCount(0);
});

test('a sheet error keeps what was typed, and a shelf error stays in its place', async ({ browser }) => {
  const page = await signIn(browser, 'Ivo');
  await clubPicker(page);
  await page.getByRole('link', { name: 'Cerrar' }).click();
  await page.getByRole('link', { name: 'Historial' }).click();
  await page.getByRole('link', { name: '+ Agregar un libro ya leído' }).click();
  await expect(page.getByPlaceholder('Buscá el libro')).toBeVisible();
  await ready(page);
  await page.getByPlaceholder('Buscá el libro').fill('rayuela');
  await page.keyboard.press('Enter');
  await page.getByRole('link', { name: /Rayuela/ }).click();
  await expect(page.getByRole('button', { name: 'Agregar al historial' })).toBeVisible();
  await ready(page);
  await page.getByLabel(/Puntaje de/).selectOption('7');
  await page.route('**/historial', async (route) => {
    const headers = { ...route.request().headers() };
    await route.continue({ headers, postData: 'ol_id=OL1W&mes=13&anio=2020' });
  });
  await page.getByRole('button', { name: 'Agregar al historial' }).click();
  await expect(page.locator('.sheet').getByRole('alert')).toHaveText('Revisá el mes, el año y los puntajes');
  await expect(page.getByLabel(/Puntaje de/)).toHaveValue('7');
  await page.getByRole('link', { name: 'Cerrar' }).click();
  await expect(page.locator('.sheet')).toHaveCount(0);

  await openBook(page, 'rayuela', 'Rayuela');
  await page.route('**/estado', async (route) => {
    await route.continue({ postData: 'estado=nada' });
  });
  await page.getByRole('button', { name: 'Quiero leer' }).click();
  await expect(page.locator('#shelf').getByRole('alert')).toHaveText('Estado inválido');
  await expect(page.getByRole('heading', { name: 'Rayuela' })).toBeVisible();
});

test('a sheet takes the focus, keeps it, and closes with Escape or the backdrop', async ({ browser }) => {
  const page = await signIn(browser, 'Foco');
  await clubPicker(page);
  const dialog = page.getByRole('dialog');
  const inside = () => page.evaluate(() => !!document.activeElement?.closest('.sheet'));
  await expect.poll(inside).toBe(true);
  for (let i = 0; i < 8; i++) {
    await page.keyboard.press('Tab');
    expect(await inside()).toBe(true);
  }
  await page.keyboard.press('Escape');
  await expect(dialog).toHaveCount(0);
  await page.getByRole('link', { name: 'Designar el siguiente libro' }).click();
  await expect(dialog).toBeVisible();
  await page.locator('.dim').click({ position: { x: 10, y: 10 } });
  await expect(dialog).toHaveCount(0);
});

test('club picker: catalog down and a vanished book are explained', async ({ browser }) => {
  const page = await signIn(browser, 'Caida');
  const box = await clubPicker(page);
  await box.fill('!caido');
  await box.press('Enter');
  await expect(page.getByText('No pudimos buscar libros ahora.')).toBeVisible();
  await page.getByPlaceholder('Buscá el libro').fill('desaparece');
  await page.keyboard.press('Enter');
  await page.getByRole('link', { name: /Libro que desaparece/ }).click();
  await expect(page.getByRole('alert')).toContainText('No pudimos cargar ese libro');
});

test('at 320px every profile tab fits and long titles do not widen the page', async ({ browser }) => {
  const page = await signIn(browser, 'Angosto');
  await page.setViewportSize({ width: 320, height: 700 });
  await page.getByRole('link', { name: /Perfil/ }).click();
  // Not 1: the tab strip clips the last tab's 1px underline overlap vertically.
  await expect(page.getByRole('link', { name: 'Diario' })).toBeInViewport({ ratio: 0.95 });
  await page.getByRole('link', { name: /Club/ }).click();
  await page.getByPlaceholder('Nombre del club').fill('x'.repeat(100));
  await page.getByRole('button', { name: 'Crear un club' }).click();
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(320);
});

test('club: going back to choose another book asks nothing', async ({ browser }) => {
  const page = await signIn(browser, 'Otra');
  await clubPicker(page);
  await page.getByRole('link', { name: 'Cerrar' }).click();
  page.once('dialog', (dialog) => dialog.accept());
  await designate(page, 'rayuela', /Rayuela/);
  await expect(page.locator('.sheet')).toHaveCount(0);
  await ready(page);
  await page.getByRole('link', { name: 'Designar el siguiente libro' }).click();
  await expect(page.getByPlaceholder('Buscá el libro')).toBeVisible();
  await ready(page);
  await page.getByPlaceholder('Buscá el libro').fill('pedro');
  await page.keyboard.press('Enter');
  await page.getByRole('link', { name: /Pedro Páramo/ }).click();
  await expect(page.getByRole('button', { name: 'Designar', exact: true })).toBeVisible();
  await ready(page);
  const questions: string[] = [];
  page.on('dialog', (dialog) => { questions.push(dialog.message()); dialog.dismiss(); });
  await page.getByRole('link', { name: 'Elegir otro libro' }).click();
  await expect(page.getByRole('link', { name: /Pedro Páramo/ })).toBeVisible();
  expect(questions).toEqual([]);
});

test('in a sheet Tab moves as usual through the rating stars', async ({ browser }) => {
  const page = await signIn(browser, 'Teclas');
  await openBook(page, 'rayuela', 'Rayuela');
  await ready(page);
  await page.getByRole('button', { name: 'Leído' }).click();
  await expect(page.locator('.sheet')).toBeVisible();
  await ready(page);
  const name = () => page.evaluate(() => (document.activeElement as HTMLInputElement).name);
  await page.locator('.sheet .close').focus();
  await page.keyboard.press('Tab');
  expect(await name()).toBe('half_stars');
  await page.keyboard.press('Tab');
  // A radio group is one Tab stop: the next one is outside the stars.
  expect(await name()).not.toBe('half_stars');
});
