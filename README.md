# OpenADFdi

Planilhas conectadas ao **Oracle Fusion Cloud** no **LibreOffice Calc** e no **ONLYOFFICE**, para **macOS e Windows**.

*English: LibreOffice and ONLYOFFICE add-ons to download, edit, validate and upload Oracle Fusion Cloud data through its public REST API. The interface follows the suite language (Portuguese or English).*

![Painel do OpenADFdi no ONLYOFFICE, com dados fictícios](docs/onlyoffice.png)

## Objetivo

O Oracle ADF Desktop Integration (ADFdi) liga planilhas ao Fusion, mas só funciona no Microsoft Excel para Windows. O OpenADFdi leva a mesma ideia a suítes de escritório abertas, também no Mac:

1. **baixar** dados do Fusion para uma aba;
2. **editar** várias linhas como em qualquer planilha;
3. **validar** antes de enviar;
4. **enviar** só o que mudou e ver o resultado de cada linha.

É um projeto independente, com código próprio sobre a API REST pública, **sem vínculo com a Oracle**.

> **Não abre as planilhas `.xlsx` que o Fusion gera para o ADFdi.** Elas usam um protocolo proprietário. Aqui a planilha nasce de um recurso REST, como `suppliers`.

## Situação atual

Versão inicial (0.1.2). Comece por um ambiente de teste, com poucas linhas.

| | macOS | Windows |
|---|---|---|
| **LibreOffice Calc** | Testado no 26.8.3 | Compatível por projeto, ainda não testado |
| **ONLYOFFICE Desktop Editors** | Testado no 10.0 | Compatível por projeto, ainda não testado |

Os testes usam um Fusion simulado, incluído no repositório. O envio ainda não foi validado em um Fusion real. Se testar no Windows ou no Fusion, conte o resultado em [Issues](https://github.com/AleCyriaco/OpenADFdi/issues), sem incluir dados da sua empresa.

## Instalar

Baixe o arquivo da sua suíte. Não descompacte.

| Suíte | Arquivo |
|---|---|
| LibreOffice | [OpenADFdi.oxt](https://github.com/AleCyriaco/OpenADFdi/releases/latest/download/OpenADFdi.oxt) |
| ONLYOFFICE | [OpenADFdi.plugin](https://github.com/AleCyriaco/OpenADFdi/releases/latest/download/OpenADFdi.plugin) |

### LibreOffice (macOS e Windows)

1. Abra **Ferramentas → Extensões** (*Tools → Extensions*).
2. Clique em **Adicionar** (*Add*) e escolha `OpenADFdi.oxt`.
3. Feche o LibreOffice por completo e abra de novo.
4. Abra uma planilha: o menu **OpenADFdi** aparece na barra de menus.

No macOS, instale por esse menu: no 26.8.3, o comando `unopkg` do terminal falhou com extensões em Python.

### ONLYOFFICE Desktop Editors (macOS e Windows)

1. Abra ou crie uma planilha.
2. Na guia **Plugins**, abra **Plugin Manager** (Gerenciador de plugins).
3. Clique em **Install plugin manually** (instalar manualmente), na parte de baixo, e escolha `OpenADFdi.plugin`.
4. Clique em **OpenADFdi** na guia Plugins: o painel abre à direita.

Se esse botão não funcionar, feche o ONLYOFFICE, descompacte o `.plugin` (é um zip) e copie o conteúdo para uma pasta chamada `{DC486850-5D4B-4543-A186-94811AE03D1D}` dentro de:

- macOS: `~/Library/Application Support/asc.onlyoffice.ONLYOFFICE/data/sdkjs-plugins/`
- Windows: `%LOCALAPPDATA%\ONLYOFFICE\DesktopEditors\data\sdkjs-plugins\`

O plugin é para o aplicativo de desktop. A versão web não foi testada.

## Usar

Os comandos são os mesmos nas duas suítes: no menu **OpenADFdi** do LibreOffice ou no painel do ONLYOFFICE. O idioma segue o da suíte: português ou, nos demais casos, inglês.

### 1. Conectar

Informe a URL do ambiente (`https://seu-ambiente.oraclecloud.com`), o usuário e a senha. Se o ambiente só aceita login único (SSO), informe um token de acesso no lugar da senha.

Seu usuário precisa ter permissão para usar o recurso pela API REST. As credenciais são verificadas no primeiro download.

### 2. Baixar

| Campo | O que informar | Exemplo |
|---|---|---|
| Recurso REST | Nome do recurso, como na documentação REST da Oracle | `suppliers` |
| Filtro (q) | Opcional. Condição para limitar as linhas | `Supplier LIKE 'A%'` |
| Colunas | Opcional. Nomes separados por vírgula; vazio traz todas | `SupplierId,Supplier` |
| Máximo de linhas | Limite do download | `500` |

Para um nível filho, use o caminho completo: `suppliers/<id>/child/sites`. Os dados entram em uma aba nova.

### 3. Editar

| Para | Faça |
|---|---|
| Alterar | Edite as células da linha |
| Criar | Preencha uma linha nova abaixo dos dados |
| Excluir | Escreva `EXCLUIR` ou `DELETE` na coluna A |

- Cabeçalho **cinza**: somente leitura. Cabeçalho com `*`: obrigatório.
- Pode ordenar e filtrar linhas. **Não** renomeie a aba nem mova, apague ou renomeie colunas.
- Ao duplicar uma linha para criar outra, apague a coluna C (oculta) da cópia.

### 4. Validar

**Validar** confere tipos, tamanhos e campos obrigatórios sem enviar nada. A coluna **Status** mostra o que será criado, atualizado ou excluído, e os erros.

### 5. Enviar

**Enviar ao Fusion** mostra um resumo e pede confirmação. Linhas com erro não são enviadas. Depois, veja a coluna **Status**:

| Status | Significado |
|---|---|
| Criado, Atualizado, Excluído | O Fusion confirmou |
| Conflito | Alguém mudou o registro depois do download. Nada foi sobrescrito: baixe de novo |
| HTTP 400 e outros erros | O Fusion recusou. O motivo aparece ao lado |
| INCERTO | A rede caiu durante o envio. **Confira no Fusion antes de reenviar** |

**Atualizar do Fusion** baixa a aba de novo e avisa se houver edições não enviadas.

## Segurança

- Senha e token ficam só na memória. O plugin lembra apenas a URL e o usuário.
- O arquivo guarda os dados baixados, com uma cópia dos originais na aba oculta `~nome`. Trate-o como dado confidencial da empresa.
- O envio só vai para o ambiente de onde a planilha veio.
- O plugin só se comunica com a URL que você informar.

## Problemas comuns

| Mensagem | O que verificar |
|---|---|
| Usuário, senha ou token recusado | Se o ambiente usa SSO, informe um token |
| Sem permissão para este recurso | Peça ao administrador do Fusion acesso ao recurso REST |
| Falha de rede ou certificado | URL, VPN e proxy da empresa |
| Esta aba não foi baixada pelo OpenADFdi | A aba foi renomeada ou não é a que você baixou |
| O cabeçalho mudou | Desfaça a mudança nas colunas ou baixe de novo |

## Limites

Sem listas de valores (LOV) e sem login SSO interativo. Envia uma requisição por linha, e cada aba trata um único nível (pai ou filho).

## Desenvolver

Precisa de Python 3 e, para os testes do ONLYOFFICE, Node.js. Não há dependências a instalar.

```bash
python3 build.py                 # gera dist/OpenADFdi.oxt e dist/OpenADFdi.plugin
python3 tests/test_core.py       # núcleo Python
node --test tests/*.test.js      # núcleo JavaScript e painel
./tests/lo_test.sh               # LibreOffice real, só no macOS
python3 tests/mock_fusion.py     # Fusion simulado
```

O Fusion simulado responde em `http://127.0.0.1:8765`, recurso `suppliers`, usuário e senha `demo`. Serve para experimentar sem tocar em um ambiente real.

- `libreoffice/`: extensão em Python/UNO. `onlyoffice/`: plugin em JavaScript. Os dois núcleos seguem as mesmas regras; mude ambos.
- Textos ficam em inglês no código e em português em `libreoffice/pythonpath/openadfdi_pt.json`.
- O ONLYOFFICE 10.0 para macOS descarta o corpo do `PATCH`. Por isso o plugin envia `POST` com `X-HTTP-Method-Override: PATCH`.

## Licença

[MIT](LICENSE): pode usar, modificar e redistribuir, mantendo o aviso de copyright. Sem garantia.

## Marcas

Oracle, Oracle Fusion e ADF são marcas da Oracle. LibreOffice e ONLYOFFICE pertencem aos respectivos donos.
