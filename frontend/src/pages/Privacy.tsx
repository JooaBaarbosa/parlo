export default function Privacy() {
  return (
    <article className="prose">
      <h1>Privacidade</h1>
      <h2>O que é guardado</h2>
      <p>
        Guardamos as mensagens e textos de cada sessão, as correções, o uso das palavras-alvo e o relatório final. No
        uso pessoal, também guardamos seu progresso de vocabulário. Na demo, guardamos o endereço IP do visitante para
        limitar o uso diário.
      </p>
      <h2>Envio para a Anthropic</h2>
      <p>
        O que você escreve no chat ou nos exercícios de escrita é enviado à API da Anthropic para gerar as respostas do
        tutor, as correções e o relatório. Não escreva dados pessoais ou sensíveis nas conversas nem nos textos.
      </p>
      <h2>Dados da demo</h2>
      <p>Os dados de quem usa a demo, incluindo sessões, mensagens, textos e relatórios, são apagados em até 24 horas.</p>
      <h2>Cookies</h2>
      <p>
        Usamos um único cookie, chamado parlo_session. Ele identifica sua sessão (visitante da demo ou dono) e é
        necessário para o funcionamento. Dura 24 horas para visitantes e 30 dias para o dono. Não usamos cookies de
        publicidade nem de rastreamento.
      </p>
    </article>
  )
}
