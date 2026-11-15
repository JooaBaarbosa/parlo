import { expect, test } from "@playwright/test"

// Same trick as flow.spec.ts: the demo allows 3 visitors per IP per day and the e2e backend trusts
// X-Forwarded-For, so each run uses its own fake address.
const fakeIp = () => `10.${Math.floor(Math.random() * 255)}.${Math.floor(Math.random() * 255)}.${1 + Math.floor(Math.random() * 253)}`
test.use({ extraHTTPHeaders: { "X-Forwarded-For": fakeIp() } })

test("reading flow: open a book, see a gloss, turn the page, resume from page 2, see the Gutenberg credit", async ({
  page,
}) => {
  // Reading needs no login: the book list is public. Everything stays in the same page (same localStorage).
  await page.goto("/")
  await page.getByRole("link", { name: "Leitura" }).click()
  await expect(page.getByRole("heading", { name: "Leitura", level: 1 })).toBeVisible()

  const book = page.getByRole("listitem").filter({ hasText: "A Small Tale" })
  await book.getByRole("link", { name: "Começar" }).click()

  await expect(page.getByRole("heading", { name: "A Small Tale" })).toBeVisible()
  await expect(page.getByText(/Página 1 de \d+/)).toBeVisible()

  // Hover a glossed word: the fake provider answers "<form> (demonstração)".
  const word = page.locator(".gloss-word").first()
  const form = ((await word.textContent()) ?? "").toLowerCase()
  await word.hover()
  await expect(page.getByRole("tooltip")).toContainText("(demonstração)")
  await expect(page.getByRole("tooltip")).toContainText(form)
  // The mouse can travel from the word down onto the tooltip without closing it (WCAG 1.4.13).
  const wordBox = (await word.boundingBox())!
  const tipBox = (await page.getByRole("tooltip").boundingBox())!
  const x = wordBox.x + Math.min(wordBox.width, tipBox.width) / 2
  const fromY = wordBox.y + wordBox.height / 2
  const toY = tipBox.y + tipBox.height / 2
  await page.mouse.move(x, fromY)
  // One step per pixel, so the pointer really passes through any gap between the two.
  await page.mouse.move(x, toY, { steps: Math.ceil(toY - fromY) })
  await expect(page.getByRole("tooltip")).toBeVisible()

  await page.getByRole("link", { name: /Próxima/ }).click()
  await expect(page.getByText(/Página 2 de \d+/)).toBeVisible()
  // The new page's title takes focus so screen readers announce it.
  await expect(page.getByRole("heading", { level: 1 })).toBeFocused()

  await expect(page.locator(".reader-credit")).toContainText("Jane Tester, A Small Tale")
  await expect(page.getByRole("link", { name: "Project Gutenberg" })).toHaveAttribute(
    "href",
    /gutenberg\.org/,
  )

  await page.getByRole("link", { name: "Leitura" }).click()
  await expect(
    page.getByRole("listitem").filter({ hasText: "A Small Tale" }).getByRole("link", { name: "Continuar na página 2" }),
  ).toBeVisible()
})
