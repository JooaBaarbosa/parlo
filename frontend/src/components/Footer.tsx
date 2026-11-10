import { Link } from "react-router-dom"

export default function Footer() {
  return (
    <footer className="footer">
      <div className="footer-inner">
        <nav aria-label="Informações legais">
          <Link to="/privacidade">Privacidade</Link>
          <Link to="/termos">Termos</Link>
        </nav>
        <p>
          Vocabulário do dataset{" "}
          <a href="https://www.kaggle.com/datasets/mohammadkhr/oxford-english-vocabulary-with-ipa-and-collocations">
            Oxford English Vocabulary (with IPA and Collocations)
          </a>
          , de Mohammad Kazem Harandi, licenciado sob{" "}
          <a href="https://creativecommons.org/licenses/by-sa/4.0/">CC BY-SA 4.0</a>.
        </p>
      </div>
    </footer>
  )
}
