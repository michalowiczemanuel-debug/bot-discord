const { Client, GatewayIntentBits, Partials, ActionRowBuilder, ButtonBuilder, ButtonStyle, EmbedBuilder, PermissionsBitField } = require("discord.js");
require("dotenv").config();

const client = new Client({
    intents: [
        GatewayIntentBits.Guilds,
        GatewayIntentBits.GuildMembers,
        GatewayIntentBits.GuildMessages,
        GatewayIntentBits.MessageContent,
        GatewayIntentBits.GuildPresences
    ],
    partials: [Partials.Channel]
});

const prefix = "?";

// --- Anti-spam ---
const mensajeRepetido = new Map();
const advertencias = new Map();
const rolesInmunes = ["⚡Owner⚡", "🔥Admin🔥"];

// --- Anti-Raid ---
const nuevosMiembros = new Map();

// --- Temporizadores y guardado de roles para suspensiones/ban temporales ---
const banTimeouts = new Map(); // userId -> timeoutId
const suspensionTimeouts = new Map(); // userId -> timeoutId
const suspendedRolesStore = new Map(); // userId -> array of role IDs

// Helper parse duration (supports s, m, h, d, w)
function parseDuration(str) {
    if (!str) return 0;
    const m = String(str).trim().match(/^(\d+)\s*(s|m|h|d|w)?$/i);
    if (!m) return 0;
    const n = parseInt(m[1], 10);
    const u = (m[2] || "s").toLowerCase();
    switch (u) {
        case "s": return n * 1000;
        case "m": return n * 60 * 1000;
        case "h": return n * 60 * 60 * 1000;
        case "d": return n * 24 * 60 * 60 * 1000;
        case "w": return n * 7 * 24 * 60 * 60 * 1000;
        default: return n * 1000;
    }
}

// Helper to create moderation embed
function createModEmbed({ title, color = 0xff0000, fields = [] }) {
    const e = new EmbedBuilder()
        .setTitle(title)
        .setColor(color)
        .setTimestamp();
    for (const f of fields) e.addFields(f);
    return e;
}

// --- BIENVENIDAS / SALIDAS ---
client.on("guildMemberAdd", async (member) => {
    const canal = member.guild.channels.cache.find(c => c.name === "bienvenidas");
    const rolAuto = member.guild.roles.cache.find(r => r.name === "🟢Amigos🟢");

    if (rolAuto) member.roles.add(rolAuto).catch(() => {});

    if (canal) {
        canal.send(
            `🎉 **¡Nuevo miembro ha llegado!** 🎉\n\n` +
            `👤 **Usuario:** ${member}\n` +
            `🏠 **Servidor:** ${member.guild.name}\n\n` +
            `✨ ¡Bienvenido al nuevo DM!`
        );
    }

    // Anti-Raid
    const canalMod = member.guild.channels.cache.find(c => c.name === "moderador");
    if (!canalMod) return;

    const ahora = Date.now();
    let lista = nuevosMiembros.get(member.guild.id) || [];
    lista.push({ id: member.id, time: ahora });

    lista = lista.filter(m => ahora - m.time <= 3600000);
    nuevosMiembros.set(member.guild.id, lista);

    if (lista.length > 6) {
        canalMod.send(`⚠️ **Alerta Anti-Raid:** ${lista.length} miembros nuevos en 1 hora.`);

        const sospechoso = await member.guild.members.fetch(member.id).catch(() => null);
        if (sospechoso) {
            const rolSospechoso = member.guild.roles.cache.find(r => r.name === "Sospechosos");
            if (rolSospechoso) await sospechoso.roles.set([rolSospechoso.id]).catch(() => {});

            member.guild.channels.cache.forEach(async canal => {
                if (canal.isTextBased()) {
                    await canal.permissionOverwrites.edit(sospechoso.id, {
                        SendMessages: false,
                        AddReactions: false,
                        Connect: false,
                        Speak: false
                    }).catch(() => {});
                }
            });

            const row = new ActionRowBuilder()
                .addComponents(
                    new ButtonBuilder()
                        .setCustomId(`ignorar_${sospechoso.id}`)
                        .setLabel('Ignorar y rol Amigos')
                        .setStyle(ButtonStyle.Success),
                    new ButtonBuilder()
                        .setCustomId(`banear_${sospechoso.id}`)
                        .setLabel('Banear')
                        .setStyle(ButtonStyle.Danger)
                );

            const aviso = await canalMod.send({
                content: `🚨 Usuario sospechoso: ${sospechoso.user.tag}`,
                components: [row]
            });

            const filter = i => i.user.id !== client.user.id;
            const collector = aviso.createMessageComponentCollector({ filter, time: 60000 });

            collector.on('collect', async i => {
                if (i.customId === `ignorar_${sospechoso.id}`) {
                    const rolAmigos = member.guild.roles.cache.find(r => r.name === "🟢Amigos🟢");
                    if (rolAmigos) await sospechoso.roles.set([rolAmigos.id]).catch(() => {});
                    await i.update({ content: `✅ Ignorado y rol Amigos añadido.`, components: [] });
                } else if (i.customId === `banear_${sospechoso.id}`) {
                    await sospechoso.ban({ reason: "Anti-Raid" }).catch(() => {});
                    await i.update({ content: `⛔ Usuario baneado.`, components: [] });
                }
            });

            collector.on('end', collected => {
                if (collected.size === 0) {
                    aviso.edit({ content: `⚠️ No se tomó acción.`, components: [] });
                }
            });
        }
    }
});

client.on("guildMemberRemove", async (member) => {
    const canal = member.guild.channels.cache.find(c => c.name === "salidas");

    if (canal) {
        canal.send(
            `👋 **Un miembro ha dejado el servidor.**\n\n` +
            `👤 **Usuario:** ${member.user.tag}\n` +
            `😔 Lamentamos que se haya ido.`
        );
    }
});

// --- MENSAJES Y SISTEMAS ---
client.on("messageCreate", async (message) => {
    if (message.author.bot) return;

    // Anti-spam
    const immune = message.member.roles.cache.some(role =>
        rolesInmunes.includes(role.name)
    );

    if (!immune) {
        let ultimo = mensajeRepetido.get(message.author.id);

        if (!ultimo) {
            mensajeRepetido.set(message.author.id, { contenido: message.content, repeticiones: 1 });
        } else {
            if (ultimo.contenido === message.content) {
                ultimo.repeticiones++;
                if (ultimo.repeticiones >= 3) {
                    let adv = advertencias.get(message.author.id) || 0;
                    advertencias.set(message.author.id, adv + 1);

                    message.author.send(`⚠️ **Advertencia de Spam**`).catch(() => {});
                    const canalMod = message.guild.channels.cache.find(c => c.name === "moderador");
                    if (canalMod) canalMod.send(`⚠️ ${message.author.tag} recibió advertencia (${adv + 1})`);

                    ultimo.repeticiones = 0;
                }
            } else {
                mensajeRepetido.set(message.author.id, { contenido: message.content, repeticiones: 1 });
            }
        }
    }

    if (!message.content.startsWith(prefix)) return;
    const args = message.content.slice(prefix.length).trim().split(/ +/g);
    const comando = args.shift().toLowerCase();

    // --- COMANDOS ORIGINALES (NO TOCADO NADA) ---

    if (comando === "off") {
        if (!message.member.permissions.has("Administrator"))
            return message.reply("No tenés permisos para apagar el bot.");
        await message.reply("El bot se apagará...");
        process.exit();
    }

    if (comando === "kick") {
        const user = message.mentions.members.first();
        if (!user) return message.reply("Mencioná a un usuario.");
        user.kick().then(() => message.reply(`Usuario expulsado: ${user.user.tag}`));
    }

    if (comando === "onrango") {
        const user = message.mentions.members.first();
        const rol = message.mentions.roles.first();
        if (!user || !rol) return message.reply("Uso: ?onrango @usuario @rol");
        user.roles.add(rol);
        message.reply(`Rol **${rol.name}** agregado a **${user.user.tag}**`);
    }

    if (comando === "offrango") {
        const user = message.mentions.members.first();
        const rol = message.mentions.roles.first();
        if (!user || !rol) return message.reply("Uso: ?offrango @usuario @rol");
        user.roles.remove(rol);
        message.reply(`Rol **${rol.name}** quitado a **${user.user.tag}**`);
    }

    if (comando === "borrarchat") {
        const canal = message.mentions.channels.first();
        if (!canal) return message.reply("Mencioná un canal.");
        canal.bulkDelete(100, true);
        message.reply(`Mensajes borrados en ${canal}.`);
    }

    if (comando === "userinfo") {
        const member = message.mentions.members.first() || message.member;
        const user = member.user;

        let permisos = [];
        if (member.permissions.has("Administrator")) permisos.push("Administrador");
        if (member.permissions.has("ManageGuild")) permisos.push("Gestionar servidor");
        if (member.permissions.has("KickMembers")) permisos.push("Expulsar miembros");
        if (member.permissions.has("BanMembers")) permisos.push("Banear miembros");
        if (permisos.length === 0) permisos.push("Ninguno");

        let actividad = "Ninguna";
        if (user.presence && user.presence.activities.length > 0) {
            let act = user.presence.activities[0];
            switch (act.type) {
                case 0: actividad = `Jugando: ${act.name}`; break;
                case 1: actividad = `Streaming: ${act.name}`; break;
                case 2: actividad = `Escuchando: ${act.name}`; break;
                case 3: actividad = `Viendo: ${act.name}`; break;
            }
        }

        let bannerURL = await user.fetch().then(u => u.bannerURL({ size: 512 })) || "No tiene banner";

        const embedInfo =
            `**📌 Información del usuario**\n` +
            `👤 **Usuario:** ${user.tag}\n` +
            `🆔 **ID:** ${user.id}\n` +
            `📅 **Cuenta creada:** ${user.createdAt.toLocaleDateString()}\n` +
            `📅 **Entró al servidor:** ${member.joinedAt.toLocaleDateString()}\n` +
            `🎭 **Roles:** ${member.roles.cache.map(r => r.name).join(", ")}\n` +
            `🔑 **Permisos importantes:** ${permisos.join(", ")}\n` +
            `🎮 **Actividad:** ${actividad}\n` +
            `🖼️ **Banner:** ${bannerURL}`;

        message.channel.send(embedInfo);
    }

    // --- ACTUALIZACIÓN: ?comprobar ---
    if (comando === "comprobar") {
        return message.channel.send(
            "**📊 Sistema funcionando correctamente**\n\n" +
            "**📌 Comandos disponibles:**\n" +
            "• ?off – Apagar bot\n" +
            "• ?kick @usuario – Expulsar\n" +
            "• ?onrango @usuario @rol – Dar rol\n" +
            "• ?offrango @usuario @rol – Quitar rol\n" +
            "• ?borrarchat #canal – Borrar chat\n" +
            "• ?userinfo – Info usuario\n" +
            "• ?ban @usuario tiempo – Banear usuario\n" +
            "• ?unban @usuario – Quitar baneo\n" +
            "• ?suspension @usuario – Suspender usuario\n" +
            "• ?unsuspension @usuario – Quitar suspensión y restaurar roles\n" +
            "• ?adv @usuario razon – Advertir al usuario\n" +
            "\n**📌 Sistemas activos:**\n" +
            "• Bienvenidas / Salidas\n" +
            "• Auto-rol\n" +
            "• Anti-spam\n" +
            "• Anti-raid\n"
        );
    }

    // --------------------------------------------------------------
    // -------------------- ?ban --------------------
    // --------------------------------------------------------------
    if (comando === "ban") {
        // Permisos
        if (!message.member.permissions.has(PermissionsBitField.Flags.BanMembers) && !message.member.permissions.has(PermissionsBitField.Flags.Administrator)) {
            return message.reply("No tenés permisos para banear (Ban Members).");
        }

        const user = message.mentions.members.first();
        const timeArg = args[1] || args[0]; // aceptar ?ban @user 10m o ?ban @user 10m
        if (!user) return message.reply("Uso: ?ban @usuario [tiempo]");

        // Seguridad: que el invocador tenga mayor jerarquía
        if (message.member.roles.highest.position <= user.roles.highest.position && message.guild.ownerId !== message.member.id) {
            return message.reply("No podés banear a un usuario con igual o mayor jerarquía.");
        }

        const ms = parseDuration(timeArg);
        const reason = `Baneado por comando (${message.author.tag})${timeArg ? ` | tiempo ${timeArg}` : ""}`;

        try {
            await user.ban({ reason });
        } catch (err) {
            console.error("Error baneando:", err);
            return message.reply("Ocurrió un error al intentar banear.");
        }

        // Embed al canal moderador
        const canalMod = message.guild.channels.cache.find(c => c.name === "moderador");
        const embedBan = createModEmbed({
            title: "⛔ Usuario Baneado",
            color: 0xff4444,
            fields: [
                { name: "Usuario", value: `${user.user.tag} (${user.id})`, inline: false },
                { name: "Moderador", value: `${message.author.tag}`, inline: true },
                { name: "Tiempo", value: ms > 0 ? `${timeArg}` : "Indefinido", inline: true },
                { name: "Razón", value: reason, inline: false }
            ]
        });
        if (canalMod) canalMod.send({ embeds: [embedBan] }).catch(() => {});

        await message.reply(`⛔ Usuario **${user.user.tag}** baneado. ${ms > 0 ? `Duración: ${timeArg}` : ""}`);

        // Si pidieron tiempo, programar desban
        if (ms > 0) {
            if (banTimeouts.has(user.id)) clearTimeout(banTimeouts.get(user.id));
            const tid = setTimeout(async () => {
                try {
                    await message.guild.members.unban(user.id, "Fin de ban temporal").catch(()=>{});
                    const embedUnbanAuto = createModEmbed({
                        title: "✅ Ban Temporal Finalizado",
                        color: 0x33cc33,
                        fields: [
                            { name: "Usuario", value: `${user.user.tag} (${user.id})`, inline: false },
                            { name: "Motivo", value: "Fin de ban temporal", inline: false },
                            { name: "Fecha", value: new Date().toLocaleString(), inline: false }
                        ]
                    });
                    if (canalMod) canalMod.send({ embeds: [embedUnbanAuto] }).catch(()=>{});
                } catch (e) {
                    console.error("Error auto-unban:", e);
                } finally {
                    banTimeouts.delete(user.id);
                }
            }, ms);
            banTimeouts.set(user.id, tid);
        }
    }

    // --------------------------------------------------------------
    // -------------------- ?unban --------------------
    // --------------------------------------------------------------
    if (comando === "unban") {
        if (!message.member.permissions.has(PermissionsBitField.Flags.BanMembers) && !message.member.permissions.has(PermissionsBitField.Flags.Administrator)) {
            return message.reply("No tenés permisos para desbanear (Ban Members).");
        }

        const param = args[0];
        if (!param) return message.reply("Uso: ?unban <ID_del_usuario>");

        const userId = param.replace(/[^0-9]/g, "");
        if (!userId) return message.reply("ID inválida.");

        try {
            await message.guild.members.unban(userId);
        } catch (err) {
            console.error("Error desbaneando:", err);
            return message.reply("No pude desbanear ese usuario (¿ID correcta? ¿está baneado?).");
        }

        const canalMod = message.guild.channels.cache.find(c => c.name === "moderador");
        const embed = createModEmbed({
            title: "🔓 Usuario Desbaneado",
            color: 0x33cc33,
            fields: [
                { name: "Usuario (ID)", value: `${userId}`, inline: false },
                { name: "Moderador", value: `${message.author.tag}`, inline: true },
                { name: "Fecha", value: new Date().toLocaleString(), inline: true }
            ]
        });
        if (canalMod) canalMod.send({ embeds: [embed] }).catch(() => {});
        message.reply(`🔓 Usuario con ID ${userId} desbaneado.`);
    }

    // --------------------------------------------------------------
    // -------------------- ?suspension --------------------
    // --------------------------------------------------------------
    if (comando === "suspension") {
        if (!message.member.permissions.has(PermissionsBitField.Flags.ModerateMembers) && !message.member.permissions.has(PermissionsBitField.Flags.Administrator)) {
            return message.reply("No tenés permisos para suspender (Moderate Members).");
        }

        const user = message.mentions.members.first();
        const timeArg = args[1] || args[0]; // permitir ?suspension @user 10m o ?suspension @user 10m
        if (!user) return message.reply("Uso: ?suspension @usuario [tiempo]");

        // Seguridad: no suspender a quien tenga mayor/igual jerarquía
        if (message.member.roles.highest.position <= user.roles.highest.position && message.guild.ownerId !== message.member.id) {
            return message.reply("No podés suspender a un usuario con igual o mayor jerarquía.");
        }

        const rolSusp = message.guild.roles.cache.find(r => r.name === "Suspension");
        if (!rolSusp) return message.reply("No existe el rol 'Suspension'.");

        // Guardar roles actuales (excluir @everyone)
        try {
            const rolesToSave = user.roles.cache.filter(r => r.id !== message.guild.id).map(r => r.id);
            suspendedRolesStore.set(user.id, rolesToSave);

            // Quitar y poner solo rol Suspension
            await user.roles.set([rolSusp.id]);
        } catch (err) {
            console.error("Error aplicando Suspension:", err);
            return message.reply("No pude aplicar la suspensión (revisá permisos/jerarquía).");
        }

        const ms = parseDuration(timeArg);
        const canalMod = message.guild.channels.cache.find(c => c.name === "moderador");
        const embedSusp = createModEmbed({
            title: "⛔ Usuario Suspendido",
            color: 0xff8800,
            fields: [
                { name: "Usuario", value: `${user.user.tag} (${user.id})`, inline: false },
                { name: "Moderador", value: `${message.author.tag}`, inline: true },
                { name: "Tiempo", value: ms > 0 ? `${timeArg}` : "Indefinido", inline: true },
                { name: "Fecha", value: new Date().toLocaleString(), inline: false }
            ]
        });
        if (canalMod) canalMod.send({ embeds: [embedSusp] }).catch(()=>{});
        await message.reply(`⛔ Usuario **${user.user.tag}** suspendido.${ms>0?` Duración: ${timeArg}`:""}`);

        // Programar restauración si viene con tiempo
        if (ms > 0) {
            if (suspensionTimeouts.has(user.id)) clearTimeout(suspensionTimeouts.get(user.id));
            const tid = setTimeout(async () => {
                try {
                    const saved = suspendedRolesStore.get(user.id) || [];
                    // restore roles
                    const u = await message.guild.members.fetch(user.id).catch(()=>null);
                    if (u) await u.roles.set(saved).catch(()=>{});
                    // aviso embed
                    const embedRest = createModEmbed({
                        title: "✅ Suspensión Finalizada",
                        color: 0x33cc33,
                        fields: [
                            { name: "Usuario", value: `${user.user.tag} (${user.id})`, inline: false },
                            { name: "Motivo", value: "Fin de suspensión temporal", inline: false },
                            { name: "Fecha", value: new Date().toLocaleString(), inline: false }
                        ]
                    });
                    if (canalMod) canalMod.send({ embeds: [embedRest] }).catch(()=>{});
                } catch (e) {
                    console.error("Error auto-restore suspension:", e);
                } finally {
                    suspensionTimeouts.delete(user.id);
                    suspendedRolesStore.delete(user.id);
                }
            }, ms);
            suspensionTimeouts.set(user.id, tid);
        }
    }

    // --------------------------------------------------------------
    // -------------------- ?unsuspension --------------------
    // --------------------------------------------------------------
    if (comando === "unsuspension") {
        if (!message.member.permissions.has(PermissionsBitField.Flags.ModerateMembers) && !message.member.permissions.has(PermissionsBitField.Flags.Administrator)) {
            return message.reply("No tenés permisos para quitar suspensiones (Moderate Members).");
        }

        const user = message.mentions.members.first();
        if (!user) return message.reply("Uso: ?unsuspension @usuario");

        const saved = suspendedRolesStore.get(user.id);
        if (!saved) return message.reply("Este usuario no tiene roles guardados por suspensión.");

        try {
            await user.roles.set(saved).catch(() => {});
            // cancelar timeout si existía
            if (suspensionTimeouts.has(user.id)) {
                clearTimeout(suspensionTimeouts.get(user.id));
                suspensionTimeouts.delete(user.id);
            }
            suspendedRolesStore.delete(user.id);
        } catch (err) {
            console.error("Error restaurando roles:", err);
            return message.reply("No pude restaurar los roles (revisá permisos/jerarquía).");
        }

        const canalMod = message.guild.channels.cache.find(c => c.name === "moderador");
        const embed = createModEmbed({
            title: "🟢 Suspensión Retirada",
            color: 0x33cc33,
            fields: [
                { name: "Usuario", value: `${user.user.tag} (${user.id})`, inline: false },
                { name: "Moderador", value: `${message.author.tag}`, inline: true },
                { name: "Fecha", value: new Date().toLocaleString(), inline: true }
            ]
        });
        if (canalMod) canalMod.send({ embeds: [embed] }).catch(()=>{});
        message.reply(`✅ Suspensión removida para ${user.user.tag}.`);
    }

    // --------------------------------------------------------------
    // -------------------- ?adv --------------------
    // --------------------------------------------------------------
    if (comando === "adv") {
        if (!message.member.permissions.has(PermissionsBitField.Flags.ModerateMembers) &&
            !message.member.permissions.has(PermissionsBitField.Flags.Administrator)) {
            return message.reply("No tenés permisos para dar advertencias.");
        }

        const user = message.mentions.members.first();
        if (!user) return message.reply("Uso correcto: ?adv @usuario razón");

        const razon = args.slice(1).join(" ");
        if (!razon) return message.reply("Debés escribir una razón.");

        // Seguridad: no advertir a alguien con mayor o igual jerarquía
        if (message.member.roles.highest.position <= user.roles.highest.position &&
            message.guild.ownerId !== message.member.id) {
            return message.reply("No podés advertir a un usuario con igual o mayor jerarquía.");
        }

        // Registrar advertencia
        const avisos = advertencias.get(user.id) || 0;
        advertencias.set(user.id, avisos + 1);

        // Aviso por MD
        user.send(`⚠️ **Recibiste una advertencia en el servidor ${message.guild.name}**\n📌 Razón: ${razon}`)
            .catch(() => {});

        // Enviar al canal moderador
        const canalMod = message.guild.channels.cache.find(c => c.name === "moderador");
        if (canalMod) {
            canalMod.send(
                `⚠️ **Advertencia aplicada**\n` +
                `👤 Usuario: ${user.user.tag} (${user.id})\n` +
                `🛠 Moderador: ${message.author.tag}\n` +
                `📌 Razón: ${razon}\n` +
                `📊 Advertencias totales: ${avisos + 1}`
            );
        }

        // Confirmación en el chat
        message.reply(`⚠️ Advertencia aplicada a **${user.user.tag}**. Total: ${avisos + 1}`);
    }
});

client.login(process.env.TOKEN);
