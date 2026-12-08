/**
 * Jarvis WhatsApp Bridge - whatsapp-web.js
 * Conecta no WhatsApp Web via QR code e encaminha mensagens pro Jarvis via HTTP
 */
import pkg from 'whatsapp-web.js';
const { Client, LocalAuth } = pkg;
import qrcode from 'qrcode-terminal';

// Configuração
const JARVIS_ENDPOINT = process.env.JARVIS_ENDPOINT || 'http://localhost:8765/whatsapp';
const SESSION_DIR = process.env.SESSION_DIR || './.wwebjs_auth';
const JARVIS_SECRET = process.env.JARVIS_SECRET || '';

const client = new Client({
  authStrategy: new LocalAuth({ dataPath: SESSION_DIR }),
  puppeteer: {
    headless: 'new',
    args: [
      '--no-sandbox',
      '--disable-setuid-sandbox',
      '--disable-dev-shm-usage',
      '--disable-accelerated-2d-canvas',
      '--no-first-run',
      '--no-zygote',
      '--single-process',
      '--disable-gpu'
    ]
  },
  // Let puppeteer download its own Chromium if no system Chrome
  browserWSEndpoint: undefined
});

let isReady = false;

function log(msg) {
  const ts = new Date().toISOString().replace('T', ' ').substring(0, 19);
  console.log(`[${ts}] ${msg}`);
}

async function forwardToJarvis(payload) {
  try {
    const headers = { 'Content-Type': 'application/json' };
    if (JARVIS_SECRET) {
      headers['Authorization'] = `Bearer ${JARVIS_SECRET}`;
    }
    const res = await fetch(JARVIS_ENDPOINT, {
      method: 'POST',
      headers,
      body: JSON.stringify(payload)
    });
    if (!res.ok) {
      log(`⚠️ Jarvis respondeu ${res.status}: ${await res.text()}`);
    } else {
      log(`✅ Enviado pro Jarvis: ${payload.type} de ${payload.from}`);
    }
  } catch (err) {
    log(`❌ Falha ao enviar pro Jarvis (${JARVIS_ENDPOINT}): ${err.message}`);
  }
}

client.on('qr', (qr) => {
  log('📱 Escaneie o QR code abaixo com o WhatsApp do celular:');
  qrcode.generate(qr, { small: true });
});

client.on('ready', () => {
  isReady = true;
  log('✅ WhatsApp conectado e pronto!');
  log(`📡 Encaminhando mensagens para: ${JARVIS_ENDPOINT}`);
});

client.on('authenticated', () => {
  log('🔐 Autenticado com sucesso');
});

client.on('auth_failure', (msg) => {
  log(`❌ Falha na autenticação: ${msg}`);
});

client.on('disconnected', (reason) => {
  isReady = false;
  log(`🔌 Desconectado: ${reason}`);
});

// Mensagens recebidas
client.on('message', async (msg) => {
  // Ignora mensagens próprias e status
  if (msg.fromMe || msg.from === 'status@broadcast') return;

  const chat = await msg.getChat();
  const contact = await msg.getContact();

  const senderName = contact.pushname || contact.name || contact.number || 'Desconhecido';
  const isGroup = chat.isGroup;

  const payload = {
    type: 'message',
    from: senderName,
    fromNumber: contact.number,
    body: msg.body,
    timestamp: msg.timestamp * 1000, // ms
    isGroup,
    groupName: isGroup ? chat.name : null,
    messageId: msg.id._serialized
  };

  log(`📨 Msg de ${senderName}${isGroup ? ` (grupo: ${chat.name})` : ''}: ${msg.body.substring(0, 80)}`);
  await forwardToJarvis(payload);
});

// Mensagens de mídia (imagem, vídeo, áudio, documento)
client.on('message_media', async (msg) => {
  if (msg.fromMe) return;

  const contact = await msg.getContact();
  const senderName = contact.pushname || contact.name || contact.number || 'Desconhecido';

  const payload = {
    type: 'media',
    from: senderName,
    fromNumber: contact.number,
    mimetype: msg.type,
    caption: msg.body || '',
    timestamp: msg.timestamp * 1000,
    messageId: msg.id._serialized
  };

  log(`🖼️ Mídia de ${senderName}: ${msg.type}`);
  await forwardToJarvis(payload);
});

// Status de conexão
client.on('change_state', (state) => {
  log(`🔄 Estado: ${state}`);
});

// Inicializa
log('🚀 Iniciando WhatsApp Bridge...');
log(`📂 Sessão em: ${SESSION_DIR}`);
client.initialize();

// Graceful shutdown
process.on('SIGINT', async () => {
  log('🛑 Encerrando...');
  await client.destroy();
  process.exit(0);
});

process.on('SIGTERM', async () => {
  log('🛑 Encerrando...');
  await client.destroy();
  process.exit(0);
});