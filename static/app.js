/**
 * 知识中台提效助手 - 前端应用
 *
 * 功能：
 * 1. RAG 智能问答（流式/快速）
 * 2. 引用来源展示（citations）
 * 3. 反馈评价系统（点赞/不喜欢 + 结构化负反馈）
 * 4. 知识库管理（列表/上传文档）
 * 5. 多会话历史管理
 */

class SmartQAApp {
    selectedScope() {
        return Array.from(document.querySelectorAll('#ragScope input:checked'), el => el.value);
    }
    restoreScope() {
        const key = 'ragScope:' + this.sessionId;
        const selected = JSON.parse(localStorage.getItem(key) || '["paper","aiops"]');
        const update = () => {
            const ids = this.selectedScope();
            localStorage.setItem(key, JSON.stringify(ids));
            document.getElementById('ragState').textContent = ids.length ? (this.ragWarning || '') : '纯模型聊天';
        };
        document.querySelectorAll('#ragScope input').forEach(el => {
            el.checked = selected.includes(el.value);
            el.onchange = update;
        });
        update();
    }
    constructor() {
        fetch('/api/kb/status').then(r => r.json()).then(({data}) => {
            if (!data.length) {document.querySelector('#ragScope').hidden = true; return;}
            document.querySelectorAll('#uploadFileItem,.kb-upload-section').forEach(el => el.style.display='none');
            this.ragWarning = data.filter(k => k.status !== 'ready').map(k => k.name + (k.status === 'failed' ? ' 不可用' : ' 仅关键词检索')).join(' · ');
            this.restoreScope();
        }).catch(() => {});

        this.apiBaseUrl = '/api';
        this.currentMode = 'stream'; // 'quick' 或 'stream'
        this.agentMode = false; // false=Chat 模式（RAG 问答），true=Agent 模式（AIOps Plan-Execute-Replan）
        this.mode = 'chat'; // 'chat' | 'agent' | 'multi-agent'
        this.sessionId = this.generateSessionId();
        this.restoreScope();
        this.isStreaming = false;
        this.currentChatHistory = [];
        this.chatHistories = this.loadChatHistories();
        this.isCurrentChatFromHistory = false;
        this.userScrolledUp = false; // 用户是否手动向上滚动

        // 反馈相关
        this.feedbackTargetMessageId = null;
        this.feedbackTargetSessionId = null;
        this.feedbackTargetQuestion = '';
        this.feedbackTargetAnswer = '';
        this.feedbackTargetCitations = [];
        this.selectedFeedbackTags = [];
        this.feedbackTags = [];

        // 停止生成
        this.abortController = null;

        this.initializeElements();
        this.bindEvents();
        this.initMarkdown();
        this.updateUI();
        this.checkAndSetCentered();

        this.renderChatHistory();
        this.loadServerChatHistories();
        this.loadFeedbackTags();
        this.loadSuggestions();
    }

    // ==================== Markdown 配置 ====================

    initMarkdown() {
        const checkMarked = () => {
            if (typeof marked !== 'undefined') {
                try {
                    marked.setOptions({
                        breaks: true,
                        gfm: true,
                        headerIds: false,
                        mangle: false,
                    });
                    if (typeof hljs !== 'undefined') {
                        marked.setOptions({
                            highlight: (code, lang) => {
                                if (lang && hljs.getLanguage(lang)) {
                                    try {
                                        return hljs.highlight(code, { language: lang }).value;
                                    } catch (err) {
                                        console.error('代码高亮失败:', err);
                                    }
                                }
                                return code;
                            },
                        });
                    }
                } catch (e) {
                    console.error('Markdown 配置失败:', e);
                }
            } else {
                setTimeout(checkMarked, 100);
            }
        };
        checkMarked();
    }

    renderMarkdown(content) {
        if (!content) return '';
        if (typeof marked === 'undefined') {
            return this.escapeHtml(content);
        }
        try {
            return marked.parse(content);
        } catch (e) {
            console.error('Markdown 渲染失败:', e);
            return this.escapeHtml(content);
        }
    }

    highlightCodeBlocks(container) {
        if (typeof hljs !== 'undefined' && container) {
            try {
                container.querySelectorAll('pre code').forEach((block) => {
                    if (!block.classList.contains('hljs')) {
                        hljs.highlightElement(block);
                    }
                });
            } catch (e) {
                console.error('代码高亮失败:', e);
            }
        }
    }

    // ==================== 元素初始化 ====================

    initializeElements() {
        this.sidebar = document.querySelector('.sidebar');
        this.newChatBtn = document.getElementById('newChatBtn');
        this.kbManageBtn = document.getElementById('kbManageBtn');

        // 顶部工具栏
        this.toolbarBugBtn = document.getElementById('toolbarBugBtn');

        this.messageInput = document.getElementById('messageInput');
        this.sendButton = document.getElementById('sendButton');
        this.stopButton = document.getElementById('stopButton');
        this.toolsBtn = document.getElementById('toolsBtn');
        this.toolsMenu = document.getElementById('toolsMenu');
        this.uploadFileItem = document.getElementById('uploadFileItem');
        this.kbManageMenuItem = document.getElementById('kbManageMenuItem');
        this.fileInput = document.getElementById('fileInput');

        // 模式切换按钮
        this.modeToggleBtn = document.getElementById('modeToggleBtn');
        this.modeLabel = document.getElementById('modeLabel');

        this.chatMessages = document.getElementById('chatMessages');
        this.loadingOverlay = document.getElementById('loadingOverlay');
        this.chatContainer = document.querySelector('.chat-container');
        this.welcomeScreen = document.getElementById('welcomeScreen');
        this.chatHistoryList = document.getElementById('chatHistoryList');
        this.notificationContainer = document.getElementById('notificationContainer');

        // 引用来源侧边栏
        this.referencesSidebar = document.getElementById('referencesSidebar');
        this.referencesList = document.getElementById('referencesList');
        this.referencesCount = document.getElementById('referencesCount');
        this.referencesCloseBtn = document.getElementById('referencesCloseBtn');

        // 反馈弹窗
        this.feedbackModal = document.getElementById('feedbackModal');
        this.feedbackModalClose = document.getElementById('feedbackModalClose');
        this.feedbackTagsContainer = document.getElementById('feedbackTagsContainer');
        this.feedbackDescription = document.getElementById('feedbackDescription');
        this.feedbackCancelBtn = document.getElementById('feedbackCancelBtn');
        this.feedbackSubmitBtn = document.getElementById('feedbackSubmitBtn');
        this.charCount = document.getElementById('charCount');

        // 知识库弹窗
        this.kbModal = document.getElementById('kbModal');
        this.kbModalClose = document.getElementById('kbModalClose');
        this.kbSelect = document.getElementById('kbSelect');
        this.kbUploadBtn = document.getElementById('kbUploadBtn');
        this.kbListContainer = document.getElementById('kbListContainer');

        // Bug上报弹窗
        this.bugReportMenuItem = document.getElementById('bugReportMenuItem');
        this.bugModal = document.getElementById('bugModal');
        this.bugModalClose = document.getElementById('bugModalClose');
        this.bugCategory = document.getElementById('bugCategory');
        this.bugTitle = document.getElementById('bugTitle');
        this.bugContent = document.getElementById('bugContent');
        this.bugAttachmentBtn = document.getElementById('bugAttachmentBtn');
        this.bugAttachmentName = document.getElementById('bugAttachmentName');
        this.bugFileInput = document.getElementById('bugFileInput');
        this.bugCancelBtn = document.getElementById('bugCancelBtn');
        this.bugSubmitBtn = document.getElementById('bugSubmitBtn');

        this.checkAndSetCentered();

        // 监听滚动：用户向上滚动时停止自动滚动到底部
        if (this.chatMessages) {
            this.chatMessages.addEventListener('scroll', () => {
                const { scrollTop, scrollHeight, clientHeight } = this.chatMessages;
                const atBottom = scrollHeight - scrollTop - clientHeight < 60;
                this.userScrolledUp = !atBottom;
            });
        }
    }

    // ==================== 事件绑定 ====================

    bindEvents() {

        if (this.newChatBtn) {
            this.newChatBtn.addEventListener('click', () => this.newChat());
        }

        // 引用来源侧边栏关闭
        if (this.referencesCloseBtn) {
            this.referencesCloseBtn.addEventListener('click', () => this.closeReferencesSidebar());
        }

        // 建议卡片（事件委托，支持动态渲染的卡片）
        const suggestionsContainer = document.querySelector('.welcome-suggestions');
        if (suggestionsContainer) {
            suggestionsContainer.addEventListener('click', (e) => {
                const card = e.target.closest('.suggestion-card');
                if (card) {
                    const question = card.getAttribute('data-question');
                    if (question && this.messageInput) {
                        this.messageInput.value = question;
                        this.sendMessage();
                    }
                }
            });
        }

        // 发送
        if (this.sendButton) {
            this.sendButton.addEventListener('click', () => this.sendMessage());
        }
        if (this.messageInput) {
            this.messageInput.addEventListener('keydown', (e) => {
                if (e.key === 'Enter' && !e.shiftKey) {
                    e.preventDefault();
                    this.sendMessage();
                }
            });
            this.messageInput.addEventListener('input', () => this.autoResizeInput());
        }

        // 停止生成
        if (this.stopButton) {
            this.stopButton.addEventListener('click', () => this.stopGeneration());
        }

        // 模式切换（Chat / Agent）
        if (this.modeToggleBtn) {
            this.modeToggleBtn.addEventListener('click', () => this.toggleAgentMode());
        }

        // 工具菜单
        if (this.toolsBtn) {
            this.toolsBtn.addEventListener('click', (e) => {
                e.stopPropagation();
                this.toggleToolsMenu();
            });
        }
        if (this.uploadFileItem) {
            this.uploadFileItem.addEventListener('click', async () => {
                this.closeToolsMenu();
                await this.openKbModal();
                // 选择文件上传需要先选知识库
                this.showNotification('请先选择知识库，再上传文件', 'info');
            });
        }
        if (this.kbManageMenuItem) {
            this.kbManageMenuItem.addEventListener('click', () => {
                this.closeToolsMenu();
                this.openKbModal();
            });
        }
        if (this.kbManageBtn) {
            this.kbManageBtn.addEventListener('click', () => this.openKbModal());
        }

        // Bug上报
        if (this.bugReportMenuItem) {
            this.bugReportMenuItem.addEventListener('click', () => {
                this.closeToolsMenu();
                this.openBugModal();
            });
        }
        if (this.toolbarBugBtn) {
            this.toolbarBugBtn.addEventListener('click', () => {
                this.openBugModal();
            });
        }
        if (this.bugModalClose) {
            this.bugModalClose.addEventListener('click', () => this.closeBugModal());
        }
        if (this.bugCancelBtn) {
            this.bugCancelBtn.addEventListener('click', () => this.closeBugModal());
        }
        if (this.bugSubmitBtn) {
            this.bugSubmitBtn.addEventListener('click', () => this.submitBug());
        }
        if (this.bugAttachmentBtn) {
            this.bugAttachmentBtn.addEventListener('click', () => {
                if (this.bugFileInput) this.bugFileInput.click();
            });
        }
        if (this.bugFileInput) {
            this.bugFileInput.addEventListener('change', (e) => this.handleBugFileSelect(e));
        }
        if (this.bugModal) {
            this.bugModal.addEventListener('click', (e) => {
                if (e.target === this.bugModal) this.closeBugModal();
            });
        }
        document.addEventListener('click', (e) => {
            if (this.toolsBtn && this.toolsMenu &&
                !this.toolsBtn.contains(e.target) && !this.toolsMenu.contains(e.target)) {
                this.closeToolsMenu();
            }
        });

        // 文件上传
        if (this.fileInput) {
            this.fileInput.addEventListener('change', (e) => this.handleFileSelect(e));
        }

        // 知识库弹窗
        if (this.kbModalClose) {
            this.kbModalClose.addEventListener('click', () => this.closeKbModal());
        }
        if (this.kbUploadBtn) {
            this.kbUploadBtn.addEventListener('click', () => {
                if (!this.kbSelect.value) {
                    this.showNotification('请先选择知识库', 'warning');
                    return;
                }
                if (this.fileInput) {
                    this.fileInput.click();
                }
            });
        }

        // 反馈弹窗
        if (this.feedbackModalClose) {
            this.feedbackModalClose.addEventListener('click', () => this.closeFeedbackModal());
        }
        if (this.feedbackCancelBtn) {
            this.feedbackCancelBtn.addEventListener('click', () => this.closeFeedbackModal());
        }
        if (this.feedbackSubmitBtn) {
            this.feedbackSubmitBtn.addEventListener('click', () => this.submitFeedback());
        }
        if (this.feedbackDescription) {
            this.feedbackDescription.addEventListener('input', () => {
                const len = this.feedbackDescription.value.length;
                if (this.charCount) {
                    this.charCount.textContent = `${len}/1000`;
                }
            });
        }

        // 点击遮罩关闭弹窗
        if (this.feedbackModal) {
            this.feedbackModal.addEventListener('click', (e) => {
                if (e.target === this.feedbackModal) this.closeFeedbackModal();
            });
        }
        if (this.kbModal) {
            this.kbModal.addEventListener('click', (e) => {
                if (e.target === this.kbModal) this.closeKbModal();
            });
        }
    }

    toggleToolsMenu() {
        if (this.toolsMenu && this.toolsBtn) {
            const wrapper = this.toolsBtn.closest('.tools-btn-wrapper');
            if (wrapper) wrapper.classList.toggle('active');
        }
    }

    closeToolsMenu() {
        if (this.toolsMenu && this.toolsBtn) {
            const wrapper = this.toolsBtn.closest('.tools-btn-wrapper');
            if (wrapper) wrapper.classList.remove('active');
        }
    }

    // ==================== 会话管理 ====================

    clearMessages() {
        // 只移除消息元素，保留欢迎界面
        if (this.chatMessages) {
            this.chatMessages.querySelectorAll('.message').forEach(el => el.remove());
        }
    }

    newChat() {
        if (this.isStreaming) {
            this.stopGeneration();
        }

        if (this.currentChatHistory.length > 0) {
            if (this.isCurrentChatFromHistory) {
                this.updateCurrentChatHistory();
            } else {
                this.saveCurrentChat();
            }
        }

        this.isStreaming = false;
        if (this.messageInput) {
            this.messageInput.value = '';
            this.autoResizeInput();
        }
        this.currentChatHistory = [];
        this.isCurrentChatFromHistory = false;
        this.userScrolledUp = false;

        if (this.chatMessages) {
            // 保留欢迎界面，只移除消息元素
            this.chatMessages.querySelectorAll('.message').forEach(el => el.remove());
        }
        this.sessionId = this.generateSessionId();
        this.restoreScope();
        this.updateUI();
        this.checkAndSetCentered();
        this.renderChatHistory();
    }

    generateSessionId() {
        return 'session_' + Math.random().toString(36).substr(2, 9) + '_' + Date.now();
    }

    loadChatHistories() {
        try {
            const stored = localStorage.getItem('chatHistories');
            return stored ? JSON.parse(stored) : [];
        } catch (e) {
            console.error('加载历史对话失败:', e);
            return [];
        }
    }

    saveChatHistories() {
        try {
            localStorage.setItem('chatHistories', JSON.stringify(this.chatHistories));
        } catch (e) {
            console.error('保存历史对话失败:', e);
        }
    }

    saveCurrentChat() {
        if (this.currentChatHistory.length === 0) return;
        const existingIndex = this.chatHistories.findIndex(h => h.id === this.sessionId);
        if (existingIndex !== -1) {
            this.updateCurrentChatHistory();
            return;
        }
        const firstUserMessage = this.currentChatHistory.find(msg => msg.type === 'user');
        const title = firstUserMessage
            ? (firstUserMessage.content.substring(0, 30) + (firstUserMessage.content.length > 30 ? '...' : ''))
            : '新对话';
        this.chatHistories.unshift({
            id: this.sessionId,
            title: title,
            messages: [...this.currentChatHistory],
            createdAt: new Date().toISOString(),
            updatedAt: new Date().toISOString(),
        });
        if (this.chatHistories.length > 50) {
            this.chatHistories = this.chatHistories.slice(0, 50);
        }
        this.saveChatHistories();
    }

    updateCurrentChatHistory() {
        if (this.currentChatHistory.length === 0) return;
        const existingIndex = this.chatHistories.findIndex(h => h.id === this.sessionId);
        if (existingIndex === -1) {
            this.saveCurrentChat();
            return;
        }
        const history = this.chatHistories[existingIndex];
        history.messages = [...this.currentChatHistory];
        history.updatedAt = new Date().toISOString();
        this.saveChatHistories();
    }

    async loadServerChatHistories() {
        try {
            const response = await fetch(`${this.apiBaseUrl}/chat/sessions`);
            if (!response.ok) return;
            const data = await response.json();
            const sessions = data.sessions || [];
            if (sessions.length === 0) return;

            const serverHistories = sessions.map(session => {
                // 保留本地已有的 messages（含 citations / messageId），避免刷新后丢失
                const localHistory = this.chatHistories.find(h => h.id === session.session_id);
                return {
                    id: session.session_id,
                    title: session.title || '新对话',
                    messages: localHistory ? localHistory.messages : [],
                    createdAt: session.created_at,
                    updatedAt: session.updated_at,
                    lastMessagePreview: session.last_message_preview || '',
                    messageCount: session.message_count || 0,
                };
            });

            // 合并：服务端数据为主，保留本地有但服务端没有的对话
            const serverIds = new Set(serverHistories.map(h => h.id));
            const localOnly = this.chatHistories.filter(h => !serverIds.has(h.id));
            this.chatHistories = [...localOnly, ...serverHistories];

            // 按更新时间倒序排列
            this.chatHistories.sort((a, b) => {
                const ta = new Date(a.updatedAt || a.createdAt || 0).getTime();
                const tb = new Date(b.updatedAt || b.createdAt || 0).getTime();
                return tb - ta;
            });

            this.saveChatHistories();
            this.renderChatHistory();
        } catch (error) {
            console.warn('加载服务端历史对话失败:', error);
        }
    }

    renderChatHistory() {
        if (!this.chatHistoryList) return;
        this.chatHistoryList.innerHTML = '';
        if (this.chatHistories.length === 0) return;

        this.chatHistories.forEach((history) => {
            const historyItem = document.createElement('div');
            historyItem.className = 'history-item';
            if (this.isCurrentChatFromHistory && this.sessionId === history.id) {
                historyItem.classList.add('active');
            }
            historyItem.dataset.historyId = history.id;
            historyItem.innerHTML = `
                <div class="history-item-content">
                    <svg class="history-item-icon" viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg">
                        <path d="M21 15a2 2 0 0 1-2 2H7L3 21V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>
                    </svg>
                    <span class="history-item-title">${this.escapeHtml(history.title)}</span>
                </div>
                <div class="history-item-actions">
                    <button class="history-item-rename" data-history-id="${history.id}" title="重命名">
                        <svg viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg">
                            <path d="M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>
                            <path d="M18.5 2.5a2.121 2.121 0 0 1 3 3L12 15l-4 1 1-4 9.5-9.5z" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>
                        </svg>
                    </button>
                    <button class="history-item-delete" data-history-id="${history.id}" title="删除">
                        <svg viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg">
                            <path d="M18 6L6 18M6 6L18 18" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>
                        </svg>
                    </button>
                </div>
            `;
            historyItem.addEventListener('click', (e) => {
                if (!e.target.closest('.history-item-actions')) {
                    this.loadChatHistory(history.id);
                }
            });
            const renameBtn = historyItem.querySelector('.history-item-rename');
            renameBtn.addEventListener('click', (e) => {
                e.stopPropagation();
                this.startRenameHistory(history.id, historyItem);
            });
            const deleteBtn = historyItem.querySelector('.history-item-delete');
            deleteBtn.addEventListener('click', (e) => {
                e.stopPropagation();
                this.deleteChatHistory(history.id);
            });
            this.chatHistoryList.appendChild(historyItem);
        });
    }

    startRenameHistory(historyId, historyItem) {
        const titleSpan = historyItem.querySelector('.history-item-title');
        if (!titleSpan) return;
        const history = this.chatHistories.find(h => h.id === historyId);
        if (!history) return;

        const input = document.createElement('input');
        input.type = 'text';
        input.className = 'history-item-rename-input';
        input.value = history.title;
        input.maxLength = 100;

        titleSpan.replaceWith(input);
        input.focus();
        input.select();

        let saved = false;
        const save = async () => {
            if (saved) return;
            saved = true;
            const newTitle = input.value.trim();
            if (!newTitle || newTitle === history.title) {
                this.renderChatHistory();
                return;
            }
            await this.renameChatHistory(historyId, newTitle);
        };
        const cancel = () => {
            if (saved) return;
            saved = true;
            this.renderChatHistory();
        };

        input.addEventListener('keydown', (e) => {
            if (e.key === 'Enter') {
                e.preventDefault();
                save();
            } else if (e.key === 'Escape') {
                e.preventDefault();
                cancel();
            }
        });
        input.addEventListener('blur', () => save());
    }

    async renameChatHistory(historyId, newTitle) {
        try {
            const response = await fetch(`/api/chat/session/${historyId}/rename`, {
                method: 'PUT',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ title: newTitle }),
            });
            if (!response.ok) {
                const errData = await response.json().catch(() => ({}));
                throw new Error(errData.detail || '重命名失败');
            }
            const result = await response.json();
            if (result.status === 'success') {
                const history = this.chatHistories.find(h => h.id === historyId);
                if (history) {
                    history.title = result.data?.title || newTitle;
                    history.updatedAt = new Date().toISOString();
                }
                this.saveChatHistories();
                this.renderChatHistory();
                this.showNotification('标题已更新', 'success');
            } else {
                throw new Error(result.message || '重命名失败');
            }
        } catch (error) {
            console.error('重命名会话失败:', error);
            this.showNotification('重命名失败: ' + error.message, 'error');
            this.renderChatHistory();
        }
    }

    async loadChatHistory(historyId) {
        const history = this.chatHistories.find(h => h.id === historyId);
        if (!history) return;

        if (this.currentChatHistory.length > 0 && this.sessionId !== historyId) {
            if (this.isCurrentChatFromHistory) {
                this.updateCurrentChatHistory();
            } else {
                this.saveCurrentChat();
            }
        }

        // 优先使用本地消息（含 citations / messageId）；本地为空时回退到后端
        let messagesToLoad = [];
        if (history.messages && history.messages.length > 0) {
            messagesToLoad = history.messages;
        } else {
            try {
                const response = await fetch(`/api/chat/session/${historyId}`);
                if (response.ok) {
                    const data = await response.json();
                    const backendHistory = data.history || [];
                    messagesToLoad = backendHistory.map(msg => {
                        // 检测 Agent 模式消息（assistant content 为 JSON）
                        if (
                            msg.role === 'assistant' &&
                            msg.content &&
                            msg.content.trim().startsWith('{')
                        ) {
                            try {
                                const parsed = JSON.parse(msg.content);
                                if (parsed && (parsed.type === 'agent' || parsed.type === 'multi_agent')) {
                                    return {
                                        type: 'assistant',
                                        content: '',
                                        isAgent: true,
                                        agentData: parsed,
                                        timestamp: msg.timestamp,
                                    };
                                }
                            } catch (e) {
                                // 非 JSON，降级为普通文本
                            }
                        }
                        return {
                            type: msg.role === 'user' ? 'user' : 'assistant',
                            content: msg.content,
                            timestamp: msg.timestamp,
                        };
                    });
                }
            } catch (error) {
                console.error('加载会话历史失败:', error);
            }
        }

        this.sessionId = history.id;
        this.restoreScope();
        this.isCurrentChatFromHistory = true;

        if (this.chatMessages) {
            this.clearMessages();
            this.currentChatHistory = messagesToLoad.map(msg => ({
                type: msg.type,
                content: msg.content,
                timestamp: msg.timestamp || new Date().toISOString(),
                messageId: msg.messageId,
                citations: msg.citations,
                isAgent: msg.isAgent,
                agentData: msg.agentData,
            }));
            messagesToLoad.forEach(msg => {
                if (msg.isAgent && msg.agentData) {
                    // 检查是多 Agent 还是单 Agent
                    if (msg.agentData.type === 'multi_agent') {
                        this.addMultiAgentMessageFromHistory(msg.agentData, msg.timestamp);
                    } else {
                        this.addAgentMessageFromHistory(msg.agentData, msg.timestamp);
                    }
                } else {
                    const options = msg.type === 'assistant' ? {
                        messageId: msg.messageId,
                        citations: msg.citations,
                    } : {};
                    this.addMessage(msg.type, msg.content, false, false, options);
                }
            });
        }
        this.checkAndSetCentered();
        this.renderChatHistory();
    }

    async deleteChatHistory(historyId) {
        try {
            const response = await fetch('/api/chat/clear', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ sessionId: historyId }),
            });
            if (!response.ok) throw new Error('清空会话失败');
            const result = await response.json();
            if (result.status === 'success') {
                this.chatHistories = this.chatHistories.filter(h => h.id !== historyId);
                this.saveChatHistories();
                this.renderChatHistory();
                if (this.sessionId === historyId) {
                    this.currentChatHistory = [];
                    if (this.chatMessages) {
                        this.clearMessages();
                    }
                    this.sessionId = this.generateSessionId();
        this.restoreScope();
                    this.checkAndSetCentered();
                }
                this.showNotification('会话已清空', 'success');
            } else {
                throw new Error(result.message || '清空会话失败');
            }
        } catch (error) {
            console.error('删除历史对话失败:', error);
            this.showNotification('删除失败: ' + error.message, 'error');
        }
    }

    // ==================== 消息发送 ====================

    autoResizeInput() {
        if (!this.messageInput) return;
        this.messageInput.style.height = 'auto';
        this.messageInput.style.height = Math.min(this.messageInput.scrollHeight, 200) + 'px';
    }

    async sendMessage() {
        let message = '';
        if (this.messageInput) {
            message = this.messageInput.value.trim();
        }
        if (!message) {
            this.showNotification('请输入消息内容', 'warning');
            return;
        }
        if (this.isStreaming) {
            this.showNotification('请等待当前对话完成', 'warning');
            return;
        }

        this.userScrolledUp = false; // 新消息重置滚动状态
        this.addMessage('user', message);
        if (this.messageInput) {
            this.messageInput.value = '';
            this.autoResizeInput();
        }

        this.isStreaming = true;
        this.updateUI();

        try {
            if (this.mode === 'multi-agent') {
                await this.sendMultiAgentMessage(message);
            } else if (this.mode === 'agent' || this.agentMode) {
                await this.sendAgentMessage(message);
            } else {
                // 默认使用流式模式
                await this.sendStreamMessage(message);
            }
        } catch (error) {
            console.error('发送消息失败:', error);
            this.addMessage('assistant', '抱歉，发送消息时出现错误：' + error.message);
        } finally {
            this.isStreaming = false;
            this.updateUI();
            if (this.currentChatHistory.length > 0) {
                if (this.isCurrentChatFromHistory) {
                    this.updateCurrentChatHistory();
                } else {
                    this.saveCurrentChat();
                }
                this.renderChatHistory();
            }
        }
    }

    // ==================== Agent 模式（AIOps Plan-Execute-Replan） ====================

    toggleAgentMode() {
        // 三态循环：chat → agent → multi-agent → chat
        const cycle = ['chat', 'agent', 'multi-agent'];
        const idx = cycle.indexOf(this.mode);
        this.mode = cycle[(idx + 1) % cycle.length];
        // 兼容旧逻辑
        this.agentMode = this.mode === 'agent' || this.mode === 'multi-agent';

        if (this.modeToggleBtn) {
            this.modeToggleBtn.dataset.mode = this.mode;
        }
        if (this.modeLabel) {
            const labels = { chat: 'Chat', agent: 'Agent', 'multi-agent': 'Multi' };
            this.modeLabel.textContent = labels[this.mode] || 'Chat';
        }
        // 切换图标显示
        const chatIcon = document.querySelector('.mode-icon-chat');
        const agentIcon = document.querySelector('.mode-icon-agent');
        const multiIcon = document.querySelector('.mode-icon-multi');
        if (chatIcon) chatIcon.style.display = this.mode === 'chat' ? '' : 'none';
        if (agentIcon) agentIcon.style.display = this.mode === 'agent' ? '' : 'none';
        if (multiIcon) multiIcon.style.display = this.mode === 'multi-agent' ? '' : 'none';
        // 更新输入框占位符
        if (this.messageInput) {
            const placeholders = {
                chat: '输入您的问题...',
                agent: '描述一个任务，Agent 会自动规划并调用工具执行…',
                'multi-agent': '描述一个任务，多个 Agent 协作完成（Supervisor-Worker）…',
            };
            this.messageInput.placeholder = placeholders[this.mode] || '输入您的问题...';
        }
        const notifMsgs = {
            chat: '已切换到 Chat 模式（RAG 问答）',
            agent: '已切换到 Agent 模式（单 Agent Plan-Execute-Replan）',
            'multi-agent': '已切换到 Multi-Agent 模式（多 Agent 协作）',
        };
        this.showNotification(notifMsgs[this.mode] || '', 'info');
    }

    // ==================== Multi-Agent 模式（Supervisor-Worker 协作） ====================

    async sendMultiAgentMessage(task) {
        this.abortController = new AbortController();

        try {
            const response = await fetch(`${this.apiBaseUrl}/aiops`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    session_id: this.sessionId,
                    task: task,
                    multi_agent: true,
                }),
                signal: this.abortController.signal,
            });

            if (!response.ok) {
                throw new Error(`HTTP错误: ${response.status}`);
            }

            // 创建 assistant 消息容器（含多 Agent 执行流程区域）
            const assistantMessageElement = this.addMessage('assistant', '', true);
            const flowContainer = this.createMultiAgentFlowContainer(task);
            const messageContentWrapper = assistantMessageElement.querySelector('.message-content-wrapper');
            if (messageContentWrapper) {
                messageContentWrapper.appendChild(flowContainer);
            }

            // 状态追踪
            const flowState = {
                routes: [],
                workerCards: {},
                report: '',
                startTime: Date.now(),
            };

            const reader = response.body.getReader();
            const decoder = new TextDecoder();
            let buffer = '';

            try {
                while (true) {
                    const { done, value } = await reader.read();
                    if (done) break;

                    buffer += decoder.decode(value, { stream: true });
                    const lines = buffer.split('\n');
                    buffer = lines.pop() || '';

                    for (const line of lines) {
                        if (line.trim() === '') continue;
                        if (line.startsWith('id:') || line.startsWith('event:')) continue;
                        if (!line.startsWith('data:')) continue;

                        const rawData = line.substring(5).trim();
                        if (rawData === '[DONE]') continue;

                        try {
                            const evt = JSON.parse(rawData);
                            this.handleMultiAgentEvent(evt, flowContainer, flowState);
                            if (evt.type === 'complete' || evt.type === 'error') {
                                this.finalizeMultiAgentFlow(assistantMessageElement, flowContainer, flowState);
                                return;
                            }
                        } catch (e) {
                            console.log('Multi-Agent SSE JSON 解析失败:', e.message);
                        }
                    }
                }
                this.finalizeMultiAgentFlow(assistantMessageElement, flowContainer, flowState);
            } catch (err) {
                if (err.name === 'AbortError') {
                    this.finalizeMultiAgentFlow(assistantMessageElement, flowContainer, flowState);
                } else {
                    throw err;
                }
            }

            // 保存到 localStorage
            const agentData = {
                type: 'multi_agent',
                task: task,
                routes: flowState.routes,
                report: flowState.report,
            };
            this.currentChatHistory.push({
                role: 'user',
                content: task,
                timestamp: new Date().toISOString(),
            });
            this.currentChatHistory.push({
                role: 'assistant',
                content: flowState.report || '(执行完成)',
                isAgent: true,
                agentData: agentData,
                timestamp: new Date().toISOString(),
            });
        } catch (error) {
            console.error('Multi-Agent 请求失败:', error);
            this.addMessage('assistant', '抱歉，Multi-Agent 执行时出现错误：' + error.message);
        }
    }

    createMultiAgentFlowContainer(task) {
        const container = document.createElement('div');
        container.className = 'agent-flow ma-flow';

        // === 可折叠的执行流程区域 ===
        const flowWrapper = document.createElement('div');
        flowWrapper.className = 'agent-flow-wrapper ma-flow-wrapper';

        // 折叠头
        const flowHeader = document.createElement('div');
        flowHeader.className = 'agent-flow-header ma-flow-header';
        flowHeader.innerHTML = `
            <svg class="agent-flow-chevron" viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg">
                <path d="M9 18l6-6-6-6" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>
            </svg>
            <svg class="agent-spinner" viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg">
                <path d="M12 2V6M12 18V22M4.93 4.93L7.76 7.76M16.24 16.24L19.07 19.07M2 12H6M18 12H22M4.93 19.07L7.76 16.24M16.24 7.76L19.07 4.93" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>
            </svg>
            <span class="agent-flow-title">🤖 多 Agent 协作流程</span>
            <span class="agent-flow-status">调度中…</span>
        `;
        flowWrapper.appendChild(flowHeader);

        // 折叠内容区
        const flowBody = document.createElement('div');
        flowBody.className = 'agent-flow-body';

        // 任务区域
        const taskDiv = document.createElement('div');
        taskDiv.className = 'agent-plan ma-task';
        taskDiv.innerHTML = `
            <div class="agent-section-header"><span>📋 任务分解</span></div>
            <div class="agent-plan-list ma-task-list"><div class="agent-plan-placeholder">等待 Supervisor 分解…</div></div>
        `;
        flowBody.appendChild(taskDiv);

        // Worker 执行区域
        const workersDiv = document.createElement('div');
        workersDiv.className = 'agent-steps ma-workers';
        flowBody.appendChild(workersDiv);

        flowWrapper.appendChild(flowBody);
        container.appendChild(flowWrapper);

        // === 最终报告区域（在折叠块外面，始终可见）===
        const reportDiv = document.createElement('div');
        reportDiv.className = 'agent-report ma-report';
        container.appendChild(reportDiv);

        // 绑定折叠/展开
        flowHeader.addEventListener('click', () => {
            flowWrapper.classList.toggle('collapsed');
        });

        return container;
    }

    handleMultiAgentEvent(evt, container, flowState) {
        const statusSpan = container.querySelector('.agent-flow-status');
        const taskList = container.querySelector('.ma-task-list');

        if (evt.type === 'start') {
            if (statusSpan) statusSpan.textContent = 'Supervisor 分析任务中…';
        } else if (evt.type === 'supervisor_route') {
            // Supervisor 决定路由到某个 Worker
            const route = {
                worker: evt.next_worker || '',
                workerName: evt.worker_name || evt.next_worker || '',
                workerEmoji: evt.worker_emoji || '🤖',
                subtask: evt.subtask || '',
                message: evt.message || '',
            };
            flowState.routes.push(route);

            // 更新任务列表
            if (taskList) {
                const placeholder = taskList.querySelector('.agent-plan-placeholder');
                if (placeholder) placeholder.remove();
                const item = document.createElement('div');
                item.className = 'agent-plan-item ma-task-item';
                item.innerHTML = `
                    <span class="plan-num">${route.workerEmoji}</span>
                    <span class="plan-text"><strong>${route.workerName}</strong>: ${this.escapeHtml(route.subtask)}</span>
                `;
                taskList.appendChild(item);
            }

            // 创建 Worker 卡片
            this.createWorkerCard(container, route, flowState);

            if (statusSpan) {
                statusSpan.textContent = `${route.workerEmoji} ${route.workerName} 执行中…`;
            }
        } else if (evt.type === 'supervisor_finish') {
            if (statusSpan) statusSpan.textContent = '生成最终报告中…';
        } else if (evt.type === 'worker_complete') {
            const worker = evt.worker || '';
            const card = flowState.workerCards[worker];
            if (card) {
                // 标记完成
                card.classList.add('done');
                const resultDiv = card.querySelector('.ma-worker-result');
                if (resultDiv) {
                    const preview = evt.result_preview || evt.result || '';
                    resultDiv.innerHTML = this.escapeHtml(preview);
                    resultDiv.style.display = '';
                }
                const statusBadge = card.querySelector('.ma-worker-status');
                if (statusBadge) statusBadge.textContent = '✅ 完成';
            }
            // 将结果存入 flowState.routes，供持久化使用
            const route = flowState.routes.find(r => r.worker === worker);
            if (route) {
                route.result = evt.result_preview || evt.result || '';
            }
            if (statusSpan) {
                statusSpan.textContent = `${evt.worker_emoji || ''} ${evt.worker_name || worker} 完成`;
            }
        } else if (evt.type === 'report') {
            flowState.report = evt.report || '';
            if (statusSpan) statusSpan.textContent = '报告已生成';
        } else if (evt.type === 'complete') {
            if (!flowState.report && evt.response) {
                flowState.report = evt.response;
            }
        } else if (evt.type === 'error') {
            flowState.error = evt.message || '执行出错';
        }
    }

    createWorkerCard(container, route, flowState) {
        const workersDiv = container.querySelector('.ma-workers');
        if (!workersDiv) return;

        const card = document.createElement('div');
        card.className = `ma-worker-card ${route.worker}`;
        card.dataset.worker = route.worker;
        card.innerHTML = `
            <div class="ma-worker-header">
                <span class="ma-worker-emoji">${route.workerEmoji}</span>
                <span class="ma-worker-name">${route.workerName}</span>
                <span class="ma-worker-subtask">${this.escapeHtml(route.subtask)}</span>
                <span class="ma-worker-status">执行中…</span>
            </div>
            <div class="ma-worker-result" style="display:none;"></div>
        `;
        workersDiv.appendChild(card);

        // 缓存卡片引用到 flowState 和 container（双写，确保 worker_complete 能找到）
        if (flowState && !flowState.workerCards) flowState.workerCards = {};
        if (flowState) flowState.workerCards[route.worker] = card;
        if (!container._workerCards) container._workerCards = {};
        container._workerCards[route.worker] = card;

        this.scrollToBottom();
    }

    finalizeMultiAgentFlow(messageElement, container, flowState) {
        // 更新 flowState.workerCards from container._workerCards
        if (container._workerCards) {
            flowState.workerCards = container._workerCards;
        }

        // 移除 streaming 类，停止闪烁光标
        if (messageElement) {
            messageElement.classList.remove('streaming');
        }

        // 隐藏 spinner
        const spinner = container.querySelector('.agent-spinner');
        if (spinner) spinner.style.display = 'none';

        // 更新折叠头状态文字
        const statusSpan = container.querySelector('.agent-flow-status');
        if (statusSpan) {
            const total = flowState.routes.length;
            if (flowState.error) {
                statusSpan.textContent = `执行失败（${total} 轮）`;
            } else {
                statusSpan.textContent = `协作完成（${total} 轮 Worker 调用）`;
            }
        }

        // 渲染最终报告
        const reportDiv = container.querySelector('.ma-report');
        if (reportDiv) {
            if (flowState.error) {
                reportDiv.innerHTML = `
                    <div class="agent-report-header error">❌ 执行失败</div>
                    <div class="agent-report-body">${this.escapeHtml(flowState.error)}</div>
                `;
                reportDiv.classList.add('has-error');
            } else if (flowState.report) {
                reportDiv.innerHTML = `
                    <div class="agent-report-header">📄 诊断报告</div>
                    <div class="agent-report-body">${this.renderMarkdown(flowState.report)}</div>
                `;
            } else {
                reportDiv.innerHTML = '<div class="agent-report-body">未生成报告</div>';
            }
        }

        // 自动折叠流程区域（成功时）
        const flowWrapper = container.querySelector('.ma-flow-wrapper');
        if (flowWrapper && !flowState.error) {
            setTimeout(() => {
                flowWrapper.classList.add('collapsed');
            }, 800);
        }

        this.scrollToBottom();
    }

    addMultiAgentMessageFromHistory(agentData, timestamp) {
        if (!agentData || agentData.type !== 'multi_agent') return;

        const task = agentData.task || '';
        const report = agentData.report || '';
        const routes = agentData.routes || [];

        // 添加用户消息
        this.addMessage('user', task, false, timestamp);

        // 创建 assistant 消息（含流程区域）
        const assistantMessageElement = this.addMessage('assistant', '', true);
        const flowContainer = this.createMultiAgentFlowContainer(task);
        const messageContentWrapper = assistantMessageElement.querySelector('.message-content-wrapper');
        if (messageContentWrapper) {
            messageContentWrapper.appendChild(flowContainer);
        }

        // 还原流程
        const flowState = { routes: routes, workerCards: {}, report: report };

        // 渲染任务列表
        const taskList = flowContainer.querySelector('.ma-task-list');
        if (taskList) {
            const placeholder = taskList.querySelector('.agent-plan-placeholder');
            if (placeholder) placeholder.remove();
            routes.forEach((r) => {
                const item = document.createElement('div');
                item.className = 'agent-plan-item ma-task-item done';
                item.innerHTML = `
                    <span class="plan-num">${r.workerEmoji || '🤖'}</span>
                    <span class="plan-text"><strong>${r.workerName || r.worker}</strong>: ${this.escapeHtml(r.subtask || '')}</span>
                `;
                taskList.appendChild(item);
            });
        }

        // 渲染 Worker 卡片
        const workersDiv = flowContainer.querySelector('.ma-workers');
        routes.forEach((r) => {
            const card = document.createElement('div');
            card.className = `ma-worker-card ${r.worker} done`;
            const resultHtml = r.result
                ? `<div class="ma-worker-result">${this.escapeHtml(r.result)}</div>`
                : '';
            card.innerHTML = `
                <div class="ma-worker-header">
                    <span class="ma-worker-emoji">${r.workerEmoji || '🤖'}</span>
                    <span class="ma-worker-name">${r.workerName || r.worker}</span>
                    <span class="ma-worker-subtask">${this.escapeHtml(r.subtask || '')}</span>
                    <span class="ma-worker-status">✅ 完成</span>
                </div>
                ${resultHtml}
            `;
            if (workersDiv) workersDiv.appendChild(card);
        });

        // 渲染报告
        const reportDiv = flowContainer.querySelector('.ma-report');
        if (reportDiv && report) {
            reportDiv.innerHTML = `
                <div class="agent-report-header">📄 诊断报告</div>
                <div class="agent-report-body">${this.renderMarkdown(report)}</div>
            `;
        }

        // 自动折叠
        const flowWrapper = flowContainer.querySelector('.ma-flow-wrapper');
        if (flowWrapper) {
            flowWrapper.classList.add('collapsed');
        }

        // 移除 streaming 类
        if (assistantMessageElement) {
            assistantMessageElement.classList.remove('streaming');
        }
    }

    async sendAgentMessage(task) {
        this.abortController = new AbortController();

        try {
            const response = await fetch(`${this.apiBaseUrl}/aiops`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ session_id: this.sessionId, task: task }),
                signal: this.abortController.signal,
            });

            if (!response.ok) {
                throw new Error(`HTTP错误: ${response.status}`);
            }

            // 创建 assistant 消息容器（含 Agent 执行流程区域）
            const assistantMessageElement = this.addMessage('assistant', '', true);
            const flowContainer = this.createAgentFlowContainer(task);
            const messageContentWrapper = assistantMessageElement.querySelector('.message-content-wrapper');
            if (messageContentWrapper) {
                messageContentWrapper.appendChild(flowContainer);
            }

            // 状态追踪
            const flowState = { plan: [], completedSteps: [], report: '', startTime: Date.now() };

            const reader = response.body.getReader();
            const decoder = new TextDecoder();
            let buffer = '';

            try {
                while (true) {
                    const { done, value } = await reader.read();
                    if (done) break;

                    buffer += decoder.decode(value, { stream: true });
                    const lines = buffer.split('\n');
                    buffer = lines.pop() || '';

                    for (const line of lines) {
                        if (line.trim() === '') continue;
                        if (line.startsWith('id:') || line.startsWith('event:')) continue;
                        if (!line.startsWith('data:')) continue;

                        const rawData = line.substring(5).trim();
                        if (rawData === '[DONE]') continue;

                        try {
                            const evt = JSON.parse(rawData);
                            this.handleAgentEvent(evt, flowContainer, flowState);
                            if (evt.type === 'complete' || evt.type === 'error') {
                                this.finalizeAgentFlow(assistantMessageElement, flowContainer, flowState);
                                return;
                            }
                        } catch (e) {
                            console.log('Agent SSE JSON 解析失败:', e.message);
                        }
                    }
                }
                this.finalizeAgentFlow(assistantMessageElement, flowContainer, flowState);
            } catch (err) {
                if (err.name === 'AbortError') {
                    this.finalizeAgentFlow(assistantMessageElement, flowContainer, flowState);
                } else {
                    throw err;
                }
            }
        } catch (error) {
            console.error('Agent 模式发送失败:', error);
            this.addMessage('assistant', '抱歉，Agent 执行时出现错误：' + error.message);
        }
    }

    /**
     * 从历史记录还原 Agent 执行流程（加载会话时调用）
     * @param agentData - {type:"agent", plan:[...], steps:[{step,result}], report:"..."}
     */
    addAgentMessageFromHistory(agentData, timestamp) {
        const messageDiv = document.createElement('div');
        messageDiv.className = 'message assistant';

        const messageAvatar = document.createElement('div');
        messageAvatar.className = 'message-avatar';
        messageAvatar.innerHTML = `
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg">
                <path d="M12 2L15.09 8.26L22 9.27L17 14.14L18.18 21.02L12 17.77L5.82 21.02L7 14.14L2 9.27L8.91 8.26L12 2Z" fill="white"/>
            </svg>
        `;
        messageDiv.appendChild(messageAvatar);

        const messageContentWrapper = document.createElement('div');
        messageContentWrapper.className = 'message-content-wrapper';

        // 构建流程容器（不包含任务块，因为用户消息已在上方显示）
        const flowContainer = document.createElement('div');
        flowContainer.className = 'agent-flow';

        const flowWrapper = document.createElement('div');
        flowWrapper.className = 'agent-flow-wrapper collapsed';  // 历史消息默认折叠
        const flowHeader = document.createElement('div');
        flowHeader.className = 'agent-flow-header';
        const planCount = (agentData.plan || []).length;
        const stepCount = (agentData.steps || []).length;
        flowHeader.innerHTML = `
            <svg class="agent-flow-chevron" viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg">
                <path d="M9 18l6-6-6-6" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>
            </svg>
            <span class="agent-flow-title">Agent 执行流程</span>
            <span class="agent-flow-status">已完成（${stepCount}/${planCount} 步）</span>
        `;

        const flowBody = document.createElement('div');
        flowBody.className = 'agent-flow-body';

        // 计划区域
        if (planCount > 0) {
            const planDiv = document.createElement('div');
            planDiv.className = 'agent-plan';
            planDiv.innerHTML = `
                <div class="agent-section-header"><span>📋 执行计划（${planCount} 步，完成 ${stepCount}）</span></div>
                <div class="agent-plan-list">
                    ${agentData.plan.map((step, i) => {
                        const isDone = i < stepCount;
                        const cls = isDone ? 'done' : 'skipped';
                        return `<div class="agent-plan-item ${cls}"><span class="plan-num">${i + 1}</span><span class="plan-text">${this.escapeHtml(step)}</span></div>`;
                    }).join('')}
                </div>
            `;
            flowBody.appendChild(planDiv);
        }

        // 步骤执行区域
        if (stepCount > 0) {
            const stepsDiv = document.createElement('div');
            stepsDiv.className = 'agent-steps';
            agentData.steps.forEach((s, i) => {
                const stepDiv = document.createElement('div');
                stepDiv.className = 'agent-step done';
                const hasResult = s.result && s.result.trim();
                stepDiv.innerHTML = `
                    <div class="agent-step-header">
                        <span class="agent-step-icon">✅</span>
                        <span class="agent-step-title">步骤 ${i + 1}</span>
                        <span class="agent-step-detail">${this.escapeHtml(s.step || '')}</span>
                    </div>
                    ${hasResult ? `<div class="agent-step-result">${this.escapeHtml(s.result)}</div>` : ''}
                `;
                stepsDiv.appendChild(stepDiv);
            });
            flowBody.appendChild(stepsDiv);
        }

        flowWrapper.appendChild(flowHeader);
        flowWrapper.appendChild(flowBody);
        flowContainer.appendChild(flowWrapper);

        // 最终报告
        if (agentData.report) {
            const reportDiv = document.createElement('div');
            reportDiv.className = 'agent-report';
            reportDiv.innerHTML = `
                <div class="agent-report-header">📄 最终报告</div>
                <div class="agent-report-body markdown-body">${this.renderMarkdown(agentData.report)}</div>
            `;
            this.highlightCodeBlocks(reportDiv);
            flowContainer.appendChild(reportDiv);
        }

        messageContentWrapper.appendChild(flowContainer);
        messageDiv.appendChild(messageContentWrapper);

        // 绑定折叠
        flowHeader.addEventListener('click', () => {
            flowWrapper.classList.toggle('collapsed');
        });

        if (this.chatMessages) {
            this.chatMessages.appendChild(messageDiv);
            this.checkAndSetCentered();
        }
    }

    createAgentFlowContainer(task) {
        const container = document.createElement('div');
        container.className = 'agent-flow';

        // === 可折叠的执行流程区域（DeepSeek 风格）===
        const flowWrapper = document.createElement('div');
        flowWrapper.className = 'agent-flow-wrapper';

        // 折叠头
        const flowHeader = document.createElement('div');
        flowHeader.className = 'agent-flow-header';
        flowHeader.innerHTML = `
            <svg class="agent-flow-chevron" viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg">
                <path d="M9 18l6-6-6-6" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>
            </svg>
            <svg class="agent-spinner" viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg">
                <path d="M12 2V6M12 18V22M4.93 4.93L7.76 7.76M16.24 16.24L19.07 19.07M2 12H6M18 12H22M4.93 19.07L7.76 16.24M16.24 7.76L19.07 4.93" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>
            </svg>
            <span class="agent-flow-title">Agent 执行流程</span>
            <span class="agent-flow-status">规划中…</span>
        `;
        flowWrapper.appendChild(flowHeader);

        // 折叠内容区
        const flowBody = document.createElement('div');
        flowBody.className = 'agent-flow-body';

        // 计划区域
        const planDiv = document.createElement('div');
        planDiv.className = 'agent-plan';
        planDiv.innerHTML = `
            <div class="agent-section-header"><span>📋 执行计划</span></div>
            <div class="agent-plan-list"><div class="agent-plan-placeholder">等待规划…</div></div>
        `;
        flowBody.appendChild(planDiv);

        // 步骤执行区域
        const stepsDiv = document.createElement('div');
        stepsDiv.className = 'agent-steps';
        flowBody.appendChild(stepsDiv);

        flowWrapper.appendChild(flowBody);
        container.appendChild(flowWrapper);

        // === 最终报告区域（在折叠块外面，始终可见）===
        const reportDiv = document.createElement('div');
        reportDiv.className = 'agent-report';
        container.appendChild(reportDiv);

        // 绑定折叠/展开
        flowHeader.addEventListener('click', () => {
            flowWrapper.classList.toggle('collapsed');
        });

        return container;
    }

    handleAgentEvent(evt, container, flowState) {
        const statusSpan = container.querySelector('.agent-flow-status');

        if (evt.type === 'plan') {
            flowState.plan = evt.plan || [];
            const list = container.querySelector('.agent-plan-list');
            if (list) {
                if (flowState.plan.length === 0) {
                    list.innerHTML = '<div class="agent-plan-placeholder">等待规划…</div>';
                } else {
                    list.innerHTML = flowState.plan
                        .map(
                            (step, i) =>
                                `<div class="agent-plan-item" data-step="${i}"><span class="plan-num">${i + 1}</span><span class="plan-text">${this.escapeHtml(step)}</span></div>`
                        )
                        .join('');
                }
            }
            if (statusSpan) statusSpan.textContent = `计划已生成（${flowState.plan.length} 步），执行中…`;
        } else if (evt.type === 'step_complete') {
            const completedStep = {
                step: evt.current_step || '',
                resultPreview: evt.result_preview || '',
                remaining: evt.remaining_steps || 0,
                index: flowState.completedSteps.length,
            };
            flowState.completedSteps.push(completedStep);
            this.renderAgentStep(container, completedStep);

            // 更新计划列表中的已完成状态
            const planItems = container.querySelectorAll('.agent-plan-item');
            if (planItems[completedStep.index]) {
                planItems[completedStep.index].classList.add('done');
            }
            if (statusSpan) {
                statusSpan.textContent = `执行中（${flowState.completedSteps.length}/${flowState.plan.length}）`;
            }
        } else if (evt.type === 'report') {
            flowState.report = evt.report || '';
            if (statusSpan) statusSpan.textContent = '生成报告中…';
        } else if (evt.type === 'complete') {
            if (!flowState.report && evt.response) {
                flowState.report = evt.response;
            }
        } else if (evt.type === 'error') {
            flowState.error = evt.message || '执行出错';
        } else if (evt.type === 'status') {
            if (evt.stage === 'replanner' && evt.message && statusSpan) {
                statusSpan.textContent = evt.message;
            }
        }
    }

    renderAgentStep(container, completedStep) {
        const stepsDiv = container.querySelector('.agent-steps');
        if (!stepsDiv) return;

        const stepDiv = document.createElement('div');
        stepDiv.className = 'agent-step done';

        const hasResult = completedStep.resultPreview && completedStep.resultPreview.trim();
        stepDiv.innerHTML = `
            <div class="agent-step-header">
                <span class="agent-step-icon">✅</span>
                <span class="agent-step-title">步骤 ${completedStep.index + 1}</span>
                <span class="agent-step-detail">${this.escapeHtml(completedStep.step)}</span>
            </div>
            ${hasResult ? `<div class="agent-step-result">${this.escapeHtml(completedStep.resultPreview)}</div>` : ''}
        `;
        stepsDiv.appendChild(stepDiv);
        this.scrollToBottom();
    }

    finalizeAgentFlow(messageElement, container, flowState) {
        // 移除 streaming 类，停止闪烁光标
        if (messageElement) {
            messageElement.classList.remove('streaming');
        }

        // 隐藏 spinner
        const spinner = container.querySelector('.agent-spinner');
        if (spinner) spinner.style.display = 'none';

        // 更新折叠头状态文字
        const statusSpan = container.querySelector('.agent-flow-status');
        if (statusSpan) {
            const total = flowState.plan.length;
            const done = flowState.completedSteps.length;
            if (flowState.error) {
                statusSpan.textContent = `执行失败（${done}/${total} 步）`;
            } else if (done < total) {
                statusSpan.textContent = `已结束（${done}/${total} 步完成）`;
            } else {
                statusSpan.textContent = `执行完成（${done}/${total} 步）`;
            }
        }

        // 标记未执行的步骤为"未执行"
        const planItems = container.querySelectorAll('.agent-plan-item');
        planItems.forEach((item, i) => {
            if (!item.classList.contains('done')) {
                item.classList.add('skipped');
            }
        });

        // 更新计划 header
        const planHeader = container.querySelector('.agent-plan .agent-section-header span');
        if (planHeader && flowState.plan.length > 0) {
            planHeader.textContent = `📋 执行计划（${flowState.plan.length} 步，完成 ${flowState.completedSteps.length}）`;
        }

        // 渲染最终报告
        const reportDiv = container.querySelector('.agent-report');
        if (reportDiv) {
            if (flowState.error) {
                reportDiv.innerHTML = `
                    <div class="agent-report-header error">❌ 执行失败</div>
                    <div class="agent-report-body">${this.escapeHtml(flowState.error)}</div>
                `;
                reportDiv.classList.add('has-error');
            } else if (flowState.report) {
                reportDiv.innerHTML = `
                    <div class="agent-report-header">📄 最终报告</div>
                    <div class="agent-report-body markdown-body">${this.renderMarkdown(flowState.report)}</div>
                `;
                this.highlightCodeBlocks(reportDiv);
            }
        }

        // 执行完成后自动折叠流程区域（保留报告可见）
        const flowWrapper = container.querySelector('.agent-flow-wrapper');
        if (flowWrapper && !flowState.error) {
            // 成功时自动折叠，让用户聚焦报告；失败时保持展开方便排查
            flowWrapper.classList.add('collapsed');
        }

        // 保存到 currentChatHistory（localStorage 镜像）
        // Agent 消息以 JSON 存储完整流程，加载历史时还原执行流程可视化
        if (flowState.report || flowState.error) {
            const agentData = {
                type: 'agent',
                plan: flowState.plan,
                steps: flowState.completedSteps.map(s => ({
                    step: s.step,
                    result: s.resultPreview,
                })),
                report: flowState.report || '',
            };
            this.currentChatHistory.push({
                type: 'assistant',
                content: JSON.stringify(agentData),
                isAgent: true,
                agentData: agentData,
                timestamp: new Date().toISOString(),
            });
        }

        this.scrollToBottom();
    }

    async sendStreamMessage(message) {
        this.abortController = new AbortController();

        try {
            const response = await fetch(`${this.apiBaseUrl}/chat_stream`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ Id: this.sessionId, Question: message, kb_ids: this.selectedScope() }),
                signal: this.abortController.signal,
            });

            if (!response.ok) {
                throw new Error(`HTTP错误: ${response.status}`);
            }

            const assistantMessageElement = this.addMessage('assistant', '', true);
            let fullResponse = '';
            let citations = [];
            let messageId = null;

            const reader = response.body.getReader();
            const decoder = new TextDecoder();
            let buffer = '';

            try {
                while (true) {
                    const { done, value } = await reader.read();
                    if (done) {
                        this.handleStreamComplete(assistantMessageElement, fullResponse, citations, messageId);
                        break;
                    }

                    buffer += decoder.decode(value, { stream: true });
                    const lines = buffer.split('\n');
                    buffer = lines.pop() || '';

                    for (const line of lines) {
                        if (line.trim() === '') continue;

                        if (line.startsWith('id:') || line.startsWith('event:')) {
                            continue;
                        } else if (line.startsWith('data:')) {
                            const rawData = line.substring(5).trim();
                            if (rawData === '[DONE]') {
                                this.handleStreamComplete(assistantMessageElement, fullResponse, citations, messageId);
                                return;
                            }

                            try {
                                const sseMessage = JSON.parse(rawData);

                                if (sseMessage.type === 'retrieving') {
                                    // 显示"正在检索知识库..."状态
                                    this.updateLoadingStatus(assistantMessageElement, '正在检索知识库...');
                                } else if (sseMessage.type === 'search_results') {
                                    citations = sseMessage.data || [];
                                    this.renderCitations(assistantMessageElement, citations);
                                    this.updateLoadingStatus(assistantMessageElement, '正在生成回答...');
                                } else if (sseMessage.type === 'content') {
                                    const content = sseMessage.data || '';
                                    fullResponse += content;
                                    const messageContent = assistantMessageElement.querySelector('.message-content');
                                    if (messageContent) {
                                        // 流式过程中用纯文本显示，避免不完整 Markdown 导致布局错乱
                                        // 移除加载态的 flex 布局，改为纵向文本渲染
                                        messageContent.classList.remove('loading-message-content');
                                        messageContent.textContent = fullResponse;
                                        this.scrollToBottom();
                                    }
                                } else if (sseMessage.type === 'done') {
                                    if (sseMessage.data) {
                                        fullResponse = sseMessage.data.answer || fullResponse;
                                        citations = sseMessage.data.citations || citations;
                                        messageId = sseMessage.data.message_id || messageId;
                                    }
                                    this.handleStreamComplete(assistantMessageElement, fullResponse, citations, messageId);
                                    return;
                                } else if (sseMessage.type === 'error') {
                                    console.error('SSE错误:', sseMessage.data);
                                    const messageContent = assistantMessageElement.querySelector('.message-content');
                                    if (messageContent) {
                                        messageContent.innerHTML = this.renderMarkdown('错误: ' + (sseMessage.data || '未知错误'));
                                    }
                                    return;
                                }
                            } catch (e) {
                                console.log('JSON解析失败，兼容处理:', e.message);
                                if (rawData) {
                                    fullResponse += rawData;
                                    const messageContent = assistantMessageElement.querySelector('.message-content');
                                    if (messageContent) {
                                        messageContent.classList.remove('loading-message-content');
                                        messageContent.textContent = fullResponse;
                                        this.scrollToBottom();
                                    }
                                }
                            }
                        }
                    }
                }
            } finally {
                reader.releaseLock();
            }
        } catch (error) {
            if (error.name === 'AbortError') {
                console.log('用户停止了生成');
            } else {
                throw error;
            }
        } finally {
            this.abortController = null;
        }
    }

    stopGeneration() {
        if (this.abortController) {
            this.abortController.abort();
        }
        this.isStreaming = false;
        this.updateUI();
    }

    // ==================== 消息渲染 ====================

    addMessage(type, content, isStreaming = false, saveToHistory = true, options = {}) {
        const isFirstMessage = this.chatMessages && this.chatMessages.querySelectorAll('.message').length === 0;

        if (!isStreaming && saveToHistory && content) {
            this.currentChatHistory.push({
                type: type,
                content: content,
                timestamp: new Date().toISOString(),
            });
        }

        const messageDiv = document.createElement('div');
        messageDiv.className = `message ${type}${isStreaming ? ' streaming' : ''}`;

        if (type === 'assistant') {
            const messageAvatar = document.createElement('div');
            messageAvatar.className = 'message-avatar';
            messageAvatar.innerHTML = `
                <svg width="20" height="20" viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg">
                    <path d="M12 2L15.09 8.26L22 9.27L17 14.14L18.18 21.02L12 17.77L5.82 21.02L7 14.14L2 9.27L8.91 8.26L12 2Z" fill="white"/>
                </svg>
            `;
            messageDiv.appendChild(messageAvatar);
        }

        const messageContentWrapper = document.createElement('div');
        messageContentWrapper.className = 'message-content-wrapper';

        const messageContent = document.createElement('div');
        messageContent.className = 'message-content';

        if (type === 'assistant' && !isStreaming) {
            messageContent.innerHTML = this.renderMarkdown(content);
            this.highlightCodeBlocks(messageContent);
        } else {
            messageContent.textContent = content;
        }

        messageContentWrapper.appendChild(messageContent);
        messageDiv.appendChild(messageContentWrapper);

        // 用户消息：在右侧添加头像
        if (type === 'user') {
            const messageAvatar = document.createElement('div');
            messageAvatar.className = 'message-avatar';
            messageAvatar.innerHTML = `
                <svg width="20" height="20" viewBox="0 0 24 24" fill="currentColor" xmlns="http://www.w3.org/2000/svg">
                    <path d="M12 12C14.21 12 16 10.21 16 8C16 5.79 14.21 4 12 4C9.79 4 8 5.79 8 8C8 10.21 9.79 12 12 12ZM12 14C9.33 14 4 15.34 4 18V20H20V18C20 15.34 14.67 14 12 14Z"/>
                </svg>
            `;
            messageDiv.appendChild(messageAvatar);
        }

        if (this.chatMessages) {
            this.chatMessages.appendChild(messageDiv);
            this.checkAndSetCentered();
            this.scrollToBottom();
        }

        // 加载历史消息时渲染引用来源和反馈按钮
        if (type === 'assistant' && !isStreaming) {
            if (options.citations && options.citations.length > 0) {
                this.renderCitations(messageDiv, options.citations);
            }
            if (options.messageId) {
                this.renderFeedbackButtons(messageDiv, options.messageId, options.citations || []);
            }
        }

        // 用户消息：添加复制按钮
        if (type === 'user') {
            const userActionsDiv = document.createElement('div');
            userActionsDiv.className = 'message-actions';
            userActionsDiv.innerHTML = `
                <button class="action-btn copy-btn" title="复制问题">
                    <svg viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg">
                        <rect x="9" y="9" width="13" height="13" rx="2" stroke="currentColor" stroke-width="2"/>
                        <path d="M5 15H4C2.89543 15 2 14.1046 2 13V4C2 2.89543 2.89543 2 4 2H13C14.1046 2 15 2.89543 15 4V5" stroke="currentColor" stroke-width="2"/>
                    </svg>
                </button>
            `;
            userActionsDiv.querySelector('.copy-btn').addEventListener('click', () => {
                navigator.clipboard.writeText(content).then(() => {
                    this.showNotification('已复制到剪贴板', 'success');
                });
            });
            messageContentWrapper.appendChild(userActionsDiv);
        }

        return messageDiv;
    }

    addLoadingMessage(content) {
        const messageDiv = document.createElement('div');
        messageDiv.className = 'message assistant';

        const messageAvatar = document.createElement('div');
        messageAvatar.className = 'message-avatar';
        messageAvatar.innerHTML = `
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg">
                <path d="M12 2L15.09 8.26L22 9.27L17 14.14L18.18 21.02L12 17.77L5.82 21.02L7 14.14L2 9.27L8.91 8.26L12 2Z" fill="white"/>
            </svg>
        `;
        messageDiv.appendChild(messageAvatar);

        const messageContentWrapper = document.createElement('div');
        messageContentWrapper.className = 'message-content-wrapper';

        const messageContent = document.createElement('div');
        messageContent.className = 'message-content loading-message-content';
        messageContent.innerHTML = `<span class="loading-text">${content}</span><span class="loading-dots"><span></span><span></span><span></span></span>`;

        messageContentWrapper.appendChild(messageContent);
        messageDiv.appendChild(messageContentWrapper);

        if (this.chatMessages) {
            this.chatMessages.appendChild(messageDiv);
            this.checkAndSetCentered();
            this.scrollToBottom();
        }

        return messageDiv;
    }

    updateLoadingStatus(messageElement, status) {
        if (!messageElement) return;
        const messageContent = messageElement.querySelector('.message-content');
        if (messageContent) {
            messageContent.innerHTML = `<span class="loading-text">${status}</span><span class="loading-dots"><span></span><span></span><span></span></span>`;
            messageContent.classList.add('loading-message-content');
        }
    }

    renderCitations(messageElement, citations) {
        if (!messageElement || !citations || citations.length === 0) return;

        const messageContentWrapper = messageElement.querySelector('.message-content-wrapper');
        if (!messageContentWrapper) return;

        // 移除已有的引用区域
        const existingCitations = messageContentWrapper.querySelector('.citations-container');
        if (existingCitations) existingCitations.remove();

        const citationsContainer = document.createElement('div');
        citationsContainer.className = 'citations-container';

        const citationsHeader = document.createElement('div');
        citationsHeader.className = 'citations-header';
        citationsHeader.innerHTML = `
            <svg class="citations-chevron" viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg">
                <path d="M9 18l6-6-6-6" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>
            </svg>
            <svg viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg">
                <path d="M9 18V5L21 3V16M9 18C9 19.6569 7.65685 21 6 21C4.34315 21 3 19.6569 3 18C3 16.3431 4.34315 15 6 15C7.65685 15 9 16.3431 9 18ZM21 13C21 14.6569 19.6569 16 18 16C16.3431 16 15 14.6569 15 13C15 11.3431 16.3431 10 18 10C19.6569 10 21 11.3431 21 13Z" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>
            </svg>
            <span>引用来源（${citations.length}）</span>
        `;

        const citationsList = document.createElement('div');
        citationsList.className = 'citations-list';

        citations.forEach(citation => {
            const citationItem = document.createElement('div');
            citationItem.className = 'citation-item';
            citationItem.title = '点击查看完整文档块内容';
            citationItem.innerHTML = `
                <div class="citation-index">${citation.index}</div>
                <div class="citation-body">
                    <div class="citation-document">${this.escapeHtml([citation.document || '未知文档', citation.section].filter(Boolean).join(' · '))}</div>
                    <div class="citation-preview">${this.escapeHtml(citation.content_preview || '')}</div>
                    <div class="citation-meta">相似度: ${(citation.similarity * 100).toFixed(1)}% · ID: ${this.escapeHtml(citation.id || '')}</div>
                </div>
            `;
            // 点击单个引用项，在右侧侧边栏展示该文档块的完整内容
            citationItem.addEventListener('click', () => {
                this.openReferencesSidebar(citation);
            });
            citationsList.appendChild(citationItem);
        });

        citationsContainer.appendChild(citationsHeader);
        citationsContainer.appendChild(citationsList);
        messageContentWrapper.appendChild(citationsContainer);

        // 默认折叠，点击 header 切换展开/收起
        citationsHeader.addEventListener('click', () => {
            const isExpanded = citationsContainer.classList.toggle('expanded');
            const chevron = citationsHeader.querySelector('.citations-chevron');
            if (chevron) {
                chevron.style.transform = isExpanded ? 'rotate(90deg)' : 'rotate(0deg)';
            }
        });
    }

    openReferencesSidebar(citation) {
        if (!this.referencesSidebar || !this.referencesList) return;

        this.referencesList.innerHTML = '';

        const card = document.createElement('div');
        card.className = 'reference-card';

        const content = citation.content || citation.content_preview || '';

        card.innerHTML = `
            <div class="reference-card-header">
                <div class="reference-index">${this.escapeHtml(String(citation.index || ''))}</div>
                <div class="reference-document">${this.escapeHtml([citation.document || '未知文档', citation.section].filter(Boolean).join(' · '))}</div>
            </div>
            <div class="reference-content">${this.escapeHtml(content)}</div>
            <div class="reference-meta">相似度: ${((citation.similarity || 0) * 100).toFixed(1)}% · ID: ${this.escapeHtml(citation.id || '')}</div>
        `;
        this.referencesList.appendChild(card);

        // 标题展示当前查看的文档名
        if (this.referencesCount) {
            this.referencesCount.textContent = `· ${[citation.document || '未知文档', citation.section].filter(Boolean).join(' · ')}`;
        }

        this.referencesSidebar.classList.add('open');
    }

    closeReferencesSidebar() {
        if (this.referencesSidebar) {
            this.referencesSidebar.classList.remove('open');
        }
    }

    renderFeedbackButtons(messageElement, messageId, citations) {
        if (!messageElement || !messageId) return;

        const messageContentWrapper = messageElement.querySelector('.message-content-wrapper');
        if (!messageContentWrapper) return;

        // 移除已有的反馈区域
        const existingActions = messageContentWrapper.querySelector('.message-actions');
        if (existingActions) existingActions.remove();

        const actionsDiv = document.createElement('div');
        actionsDiv.className = 'message-actions';
        actionsDiv.dataset.messageId = messageId;

        const chunkIds = citations ? citations.map(c => c.id).filter(id => id) : [];

        actionsDiv.innerHTML = `
            <button class="action-btn like-btn" data-rating="like" title="点赞">
                <svg viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg">
                    <path d="M7 22V11M2 13V20C2 21.1046 2.89543 22 4 22H17.4C18.9 22 20.2 20.9 20.4 19.4L21.3 13.4C21.5 11.9 20.3 10.5 18.8 10.5H14C13.4 10.5 13 10 13.1 9.4L13.6 6.4C13.8 5.4 13.2 4.3 12.3 3.9C11.3 3.5 10.2 3.9 9.6 4.8L7 9" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>
                </svg>
                <span>赞</span>
            </button>
            <button class="action-btn dislike-btn" data-rating="dislike" title="不喜欢">
                <svg viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg">
                    <path d="M17 2V13M22 11V4C22 2.89543 21.1046 2 20 2H6.6C5.1 2 3.8 3.1 3.6 4.6L2.7 10.6C2.5 12.1 3.7 13.5 5.2 13.5H10C10.6 13.5 11 14 10.9 14.6L10.4 17.6C10.2 18.6 10.8 19.7 11.7 20.1C12.7 20.5 13.8 20.1 14.4 19.2L17 15" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>
                </svg>
                <span>踩</span>
            </button>
            <button class="action-btn copy-btn" title="复制回答">
                <svg viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg">
                    <rect x="9" y="9" width="13" height="13" rx="2" stroke="currentColor" stroke-width="2"/>
                    <path d="M5 15H4C2.89543 15 2 14.1046 2 13V4C2 2.89543 2.89543 2 4 2H13C14.1046 2 15 2.89543 15 4V5" stroke="currentColor" stroke-width="2"/>
                </svg>
            </button>
        `;

        // 绑定反馈按钮事件
        const likeBtn = actionsDiv.querySelector('.like-btn');
        const dislikeBtn = actionsDiv.querySelector('.dislike-btn');
        const copyBtn = actionsDiv.querySelector('.copy-btn');

        likeBtn.addEventListener('click', () => {
            this.openFeedbackModal(messageId, 'like', chunkIds);
        });
        dislikeBtn.addEventListener('click', () => {
            this.openFeedbackModal(messageId, 'dislike', chunkIds);
        });
        copyBtn.addEventListener('click', () => {
            const content = messageElement.querySelector('.message-content');
            if (content) {
                navigator.clipboard.writeText(content.textContent || '').then(() => {
                    this.showNotification('已复制到剪贴板', 'success');
                });
            }
        });

        messageContentWrapper.appendChild(actionsDiv);

        // 检查已有反馈状态
        this.checkExistingFeedback(messageId, actionsDiv);
    }

    async checkExistingFeedback(messageId, actionsDiv) {
        try {
            const response = await fetch(`${this.apiBaseUrl}/feedback/message/${messageId}`);
            if (!response.ok) return;
            const data = await response.json();
            if (data.data) {
                const rating = data.data.rating;
                if (rating === 'like') {
                    actionsDiv.querySelector('.like-btn').classList.add('active');
                } else if (rating === 'dislike') {
                    actionsDiv.querySelector('.dislike-btn').classList.add('active');
                }
            }
        } catch (e) {
            // 忽略错误
        }
    }

    handleStreamComplete(messageElement, fullResponse, citations, messageId) {
        if (!messageElement) return;
        messageElement.classList.remove('streaming');

        const messageContent = messageElement.querySelector('.message-content');
        if (messageContent) {
            messageContent.classList.remove('loading-message-content');
            messageContent.innerHTML = this.renderMarkdown(fullResponse);
            this.highlightCodeBlocks(messageContent);
        }

        // 渲染引用来源
        if (citations && citations.length > 0) {
            this.renderCitations(messageElement, citations);
        }

        // 渲染反馈按钮
        if (messageId) {
            this.renderFeedbackButtons(messageElement, messageId, citations);
        }

        // 保存到历史
        if (fullResponse) {
            this.currentChatHistory.push({
                type: 'assistant',
                content: fullResponse,
                timestamp: new Date().toISOString(),
                messageId: messageId,
                citations: citations,
            });
            if (this.isCurrentChatFromHistory) {
                this.updateCurrentChatHistory();
            } else {
                this.saveCurrentChat();
            }
            this.renderChatHistory();
        }
    }

    checkAndSetCentered() {
        if (this.chatMessages && this.welcomeScreen) {
            const hasMessages = this.chatMessages.querySelectorAll('.message').length > 0;
            this.welcomeScreen.style.display = hasMessages ? 'none' : 'flex';
        }
    }

    scrollToBottom() {
        if (this.chatMessages && !this.userScrolledUp) {
            requestAnimationFrame(() => {
                this.chatMessages.scrollTop = this.chatMessages.scrollHeight;
            });
        }
    }

    // ==================== UI 更新 ====================

    updateUI() {
        if (this.sendButton) {
            this.sendButton.style.display = this.isStreaming ? 'none' : 'flex';
        }
        if (this.stopButton) {
            this.stopButton.style.display = this.isStreaming ? 'flex' : 'none';
        }
        if (this.messageInput) {
            this.messageInput.disabled = false; // 允许输入（不锁定）
            if (!this.isStreaming) {
                this.messageInput.focus();
            }
        }
    }

    // ==================== 反馈系统 ====================

    async loadFeedbackTags() {
        try {
            const response = await fetch(`${this.apiBaseUrl}/feedback/tags`);
            if (!response.ok) return;
            const data = await response.json();

            this.feedbackTags = (data.data && data.data.tags) || [];
        } catch (e) {
            console.warn('加载反馈标签失败:', e);
        }
    }

    // ==================== 推荐问题 ====================

    async loadSuggestions() {
        try {
            const response = await fetch(`${this.apiBaseUrl}/chat/suggestions?limit=4`);
            if (!response.ok) return;
            const data = await response.json();
            const suggestions = (data.data && data.data.suggestions) || [];

            // 默认推荐问题（点赞数据不足时补充）
            const defaults = [
                { question: '寿险投保规则是什么？', label: '寿险投保规则', icon: '📋' },
                { question: '体检标准有哪些？', label: '体检标准说明', icon: '🏥' },
                { question: '残疾人员投保有什么限制？', label: '残疾人员投保', icon: '📋' },
                { question: '人身险保额财务及契约调查规则', label: '保额调查规则', icon: '💰' },
            ];

            const usedQuestions = new Set();
            const combined = [];

            // 优先使用点赞热门问题
            for (const s of suggestions) {
                if (combined.length >= 4) break;
                const q = s.question;
                if (usedQuestions.has(q)) continue;
                usedQuestions.add(q);
                const label = q.length > 8 ? q.substring(0, 8) + '…' : q;
                combined.push({ question: q, label, icon: '🔥' });
            }

            // 不足 4 条时用默认问题补齐
            for (const d of defaults) {
                if (combined.length >= 4) break;
                if (usedQuestions.has(d.question)) continue;
                usedQuestions.add(d.question);
                combined.push(d);
            }

            if (combined.length > 0) {
                this.renderSuggestions(combined);
            }
        } catch (e) {
            console.warn('加载推荐问题失败:', e);
        }
    }

    renderSuggestions(suggestions) {
        const container = document.querySelector('.welcome-suggestions');
        if (!container) return;
        container.innerHTML = suggestions.map(s => `
            <div class="suggestion-card" data-question="${this.escapeHtml(s.question)}">
                <div class="suggestion-icon">${s.icon}</div>
                <div class="suggestion-text">${this.escapeHtml(s.label)}</div>
            </div>
        `).join('');
    }

    openFeedbackModal(messageId, rating, chunkIds) {
        this.feedbackTargetMessageId = messageId;
        this.feedbackTargetRating = rating;
        this.feedbackTargetChunkIds = chunkIds || [];

        // 获取消息内容
        const messageElement = document.querySelector(`.message-actions[data-message-id="${messageId}"]`)?.closest('.message');
        if (messageElement) {
            const content = messageElement.querySelector('.message-content');
            this.feedbackTargetAnswer = content ? content.textContent : '';
            // 获取问题（上一条用户消息）
            const prevMessage = messageElement.previousElementSibling;
            if (prevMessage && prevMessage.classList.contains('user')) {
                const userContent = prevMessage.querySelector('.message-content');
                this.feedbackTargetQuestion = userContent ? userContent.textContent : '';
            }
        }

        // 重置选中状态
        this.selectedFeedbackTags = [];
        if (this.feedbackDescription) {
            this.feedbackDescription.value = '';
            if (this.charCount) this.charCount.textContent = '0/1000';
        }

        // 渲染标签
        if (this.feedbackTagsContainer) {
            this.feedbackTagsContainer.innerHTML = '';
            this.feedbackTags.forEach(tag => {
                const tagEl = document.createElement('div');
                tagEl.className = 'feedback-tag';
                tagEl.textContent = tag;
                tagEl.addEventListener('click', () => {
                    tagEl.classList.toggle('selected');
                    if (tagEl.classList.contains('selected')) {
                        if (!this.selectedFeedbackTags.includes(tag)) {
                            this.selectedFeedbackTags.push(tag);
                        }
                    } else {
                        this.selectedFeedbackTags = this.selectedFeedbackTags.filter(t => t !== tag);
                    }
                });
                this.feedbackTagsContainer.appendChild(tagEl);
            });
        }

        // 更新弹窗标题
        const modalTitle = this.feedbackModal.querySelector('.modal-title');
        if (modalTitle) {
            modalTitle.textContent = rating === 'like' ? '感谢您的反馈' : '帮助我们改进';
        }

        // 赞 → 直接提交；不喜欢 → 显示结构化选项
        if (rating === 'like') {
            this.submitFeedback();
            return;
        }

        if (this.feedbackModal) {
            this.feedbackModal.style.display = 'flex';
        }
    }

    closeFeedbackModal() {
        if (this.feedbackModal) {
            this.feedbackModal.style.display = 'none';
        }
        this.feedbackTargetMessageId = null;
        this.selectedFeedbackTags = [];
    }

    async submitFeedback() {
        if (!this.feedbackTargetMessageId) {
            this.showNotification('反馈信息缺失', 'error');
            return;
        }

        const description = this.feedbackDescription ? this.feedbackDescription.value.trim() : '';

        try {
            const response = await fetch(`${this.apiBaseUrl}/feedback`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    sessionId: this.sessionId,
                    messageId: this.feedbackTargetMessageId,
                    rating: this.feedbackTargetRating,
                    question: this.feedbackTargetQuestion || '',
                    answer: this.feedbackTargetAnswer || '',
                    feedbackTags: this.feedbackTargetRating === 'dislike' ? this.selectedFeedbackTags : [],
                    feedbackDescription: description,
                    chunkIds: this.feedbackTargetChunkIds || [],
                }),
            });

            if (!response.ok) {
                throw new Error(`HTTP错误: ${response.status}`);
            }

            const data = await response.json();
            if (data.status === 'success') {
                this.showNotification('反馈已提交，感谢您的帮助！', 'success');
                // 更新按钮状态
                const actionsDiv = document.querySelector(`.message-actions[data-message-id="${this.feedbackTargetMessageId}"]`);
                if (actionsDiv) {
                    if (this.feedbackTargetRating === 'like') {
                        actionsDiv.querySelector('.like-btn').classList.add('active');
                        actionsDiv.querySelector('.dislike-btn').classList.remove('active');
                    } else {
                        actionsDiv.querySelector('.dislike-btn').classList.add('active');
                        actionsDiv.querySelector('.like-btn').classList.remove('active');
                    }
                }
                this.closeFeedbackModal();
            } else {
                throw new Error(data.message || '提交失败');
            }
        } catch (error) {
            console.error('提交反馈失败:', error);
            this.showNotification('提交反馈失败: ' + error.message, 'error');
        }
    }

    // ==================== 知识库管理 ====================

    async openKbModal() {
        if (this.kbModal) {
            this.kbModal.style.display = 'flex';
        }
        await this.loadKnowledgeBases();
    }

    closeKbModal() {
        if (this.kbModal) {
            this.kbModal.style.display = 'none';
        }
    }

    async loadKnowledgeBases() {
        try {
            const response = await fetch(`${this.apiBaseUrl}/knowledge-bases`);
            if (!response.ok) {
                throw new Error(`HTTP错误: ${response.status}`);
            }
            const data = await response.json();
            const kbs = data.data || [];

            // 填充下拉框
            if (this.kbSelect) {
                this.kbSelect.innerHTML = '<option value="">请选择知识库...</option>' +
                    kbs.map(kb => `<option value="${kb.id}">${this.escapeHtml(kb.name)}</option>`).join('');
            }

            // 渲染知识库列表
            if (this.kbListContainer) {
                this.kbListContainer.innerHTML = '';
                if (kbs.length === 0) {
                    this.kbListContainer.innerHTML = '<div class="empty-state">暂无知识库</div>';
                } else {
                    for (const kb of kbs) {
                        const kbItem = document.createElement('div');
                        kbItem.className = 'kb-item';
                        kbItem.innerHTML = `
                            <div class="kb-item-info">
                                <div class="kb-item-name">${this.escapeHtml(kb.name)}</div>
                                <div class="kb-item-id">ID: ${this.escapeHtml(kb.id)}</div>
                            </div>
                            <button class="btn btn-small" data-kb-id="${kb.id}">查看文档</button>
                        `;
                        kbItem.querySelector('button').addEventListener('click', () => {
                            this.viewKbDocuments(kb.id, kb.name);
                        });
                        this.kbListContainer.appendChild(kbItem);
                    }
                }
            }
        } catch (error) {
            console.error('加载知识库列表失败:', error);
            this.showNotification('加载知识库失败: ' + error.message, 'error');
        }
    }

    async viewKbDocuments(kbId, kbName) {
        try {
            const response = await fetch(`${this.apiBaseUrl}/knowledge-bases/${kbId}/docs`);
            if (!response.ok) {
                throw new Error(`HTTP错误: ${response.status}`);
            }
            const data = await response.json();
            const docs = data.data || [];

            if (docs.length === 0) {
                this.showNotification(`知识库「${kbName}」中暂无文档`, 'info');
            } else {
                const docList = docs.map(d => `• ${d.name}`).join('\n');
                this.showNotification(`知识库「${kbName}」有 ${docs.length} 个文档:\n${docList}`, 'info');
            }
        } catch (error) {
            console.error('查看文档失败:', error);
            this.showNotification('查看文档失败: ' + error.message, 'error');
        }
    }

    handleFileSelect(event) {
        const file = event.target.files[0];
        if (file) {
            this.uploadFile(file);
        }
    }

    async uploadFile(file) {
        const kbId = this.kbSelect ? this.kbSelect.value : '';
        if (!kbId) {
            this.showNotification('请先选择知识库', 'warning');
            return;
        }

        const maxSize = 50 * 1024 * 1024;
        if (file.size > maxSize) {
            this.showNotification('文件大小不能超过50MB', 'error');
            return;
        }

        this.isStreaming = true;
        this.updateUI();
        this.showUploadOverlay(true, file.name);

        try {
            const formData = new FormData();
            formData.append('file', file);
            formData.append('kb_id', kbId);
            formData.append('auto_parse', 'true');

            const response = await fetch(`${this.apiBaseUrl}/upload`, {
                method: 'POST',
                body: formData,
            });

            if (!response.ok) {
                throw new Error(`HTTP错误: ${response.status}`);
            }

            const data = await response.json();
            if ((data.code === 200 || data.message === 'success') && data.data) {
                this.showNotification(`${file.name} 上传成功`, 'success');
                this.addMessage('user', `上传文档: ${file.name}`);
                this.addMessage('assistant', `文档「${file.name}」已成功上传到知识库，系统将自动解析并建立索引。`);
            } else {
                throw new Error(data.message || '上传失败');
            }
        } catch (error) {
            console.error('文件上传失败:', error);
            this.showNotification('文件上传失败: ' + error.message, 'error');
        } finally {
            if (this.fileInput) this.fileInput.value = '';
            this.isStreaming = false;
            this.showUploadOverlay(false);
            this.updateUI();
        }
    }

    // ==================== Bug 上报 ====================

    openBugModal() {
        // 重置表单
        if (this.bugTitle) this.bugTitle.value = '';
        if (this.bugContent) this.bugContent.value = '';
        if (this.bugFileInput) this.bugFileInput.value = '';
        if (this.bugAttachmentName) this.bugAttachmentName.textContent = '未选择文件';
        this.bugAttachmentFile = null;

        // 尝试预填当前对话上下文
        this.bugContextQuery = '';
        this.bugContextAnswer = '';
        if (this.currentChatHistory && this.currentChatHistory.length > 0) {
            const lastAssistant = [...this.currentChatHistory].reverse().find(m => m.type === 'assistant');
            const lastUser = [...this.currentChatHistory].reverse().find(m => m.type === 'user');
            if (lastUser) this.bugContextQuery = lastUser.content || '';
            if (lastAssistant) this.bugContextAnswer = lastAssistant.content || '';
        }

        if (this.bugModal) {
            this.bugModal.style.display = 'flex';
        }
    }

    closeBugModal() {
        if (this.bugModal) {
            this.bugModal.style.display = 'none';
        }
        this.bugAttachmentFile = null;
    }

    handleBugFileSelect(event) {
        const file = event.target.files[0];
        if (!file) return;

        const maxSize = 20 * 1024 * 1024;
        if (file.size > maxSize) {
            this.showNotification('附件大小不能超过20MB', 'error');
            if (this.bugFileInput) this.bugFileInput.value = '';
            return;
        }

        this.bugAttachmentFile = file;
        if (this.bugAttachmentName) {
            this.bugAttachmentName.textContent = file.name;
        }
    }

    async submitBug() {
        const category = this.bugCategory ? this.bugCategory.value : '';
        const title = this.bugTitle ? this.bugTitle.value.trim() : '';
        const content = this.bugContent ? this.bugContent.value.trim() : '';

        if (!title) {
            this.showNotification('请填写Bug标题', 'warning');
            return;
        }
        if (!content) {
            this.showNotification('请填写Bug详细描述', 'warning');
            return;
        }

        const formData = new FormData();
        formData.append('reporter', 'anonymous');
        formData.append('category', category);
        formData.append('title', title);
        formData.append('content', content);
        formData.append('session_id', this.sessionId || '');
        formData.append('query', this.bugContextQuery || '');
        formData.append('answer', this.bugContextAnswer || '');
        if (this.bugAttachmentFile) {
            formData.append('attachment', this.bugAttachmentFile);
        }

        this.showUploadOverlay(true);
        const loadingText = this.loadingOverlay ? this.loadingOverlay.querySelector('.loading-text') : null;
        const loadingSubtext = this.loadingOverlay ? this.loadingOverlay.querySelector('.loading-subtext') : null;
        if (loadingText) loadingText.textContent = '正在提交Bug...';
        if (loadingSubtext) loadingSubtext.textContent = '请稍候';

        try {
            const response = await fetch(`${this.apiBaseUrl}/bug/report`, {
                method: 'POST',
                body: formData,
            });

            if (!response.ok) {
                throw new Error(`HTTP错误: ${response.status}`);
            }

            const data = await response.json();
            if (data.code === 200) {
                this.showNotification('Bug上报成功，感谢您的反馈！', 'success');
                this.closeBugModal();
            } else {
                throw new Error(data.message || data.detail || '提交失败');
            }
        } catch (error) {
            console.error('Bug上报失败:', error);
            this.showNotification('Bug上报失败: ' + error.message, 'error');
        } finally {
            this.showUploadOverlay(false);
            if (loadingText) loadingText.textContent = '正在处理...';
            if (loadingSubtext) loadingSubtext.textContent = '请稍候';
        }
    }

    // ==================== 通知 ====================

    showNotification(message, type = 'info') {
        const notification = document.createElement('div');
        notification.className = `notification ${type}`;
        notification.textContent = message;
        notification.style.cssText = `
            position: fixed;
            top: 20px;
            right: 20px;
            padding: 15px 20px;
            border-radius: 8px;
            color: white;
            font-weight: 500;
            z-index: 10000;
            animation: slideIn 0.3s ease;
            max-width: 400px;
            white-space: pre-line;
            box-shadow: 0 4px 12px rgba(0,0,0,0.15);
        `;
        const colors = {
            info: '#1a73e8',
            success: '#34a853',
            warning: '#fbbc04',
            error: '#ea4335',
        };
        notification.style.backgroundColor = colors[type] || colors.info;
        document.body.appendChild(notification);
        setTimeout(() => {
            notification.style.animation = 'slideOut 0.3s ease';
            setTimeout(() => {
                if (notification.parentNode) notification.parentNode.removeChild(notification);
            }, 300);
        }, 3000);
    }

    showUploadOverlay(show, fileName = '') {
        if (this.loadingOverlay) {
            if (show) {
                this.loadingOverlay.style.display = 'flex';
                const loadingText = this.loadingOverlay.querySelector('.loading-text');
                const loadingSubtext = this.loadingOverlay.querySelector('.loading-subtext');
                if (loadingText) loadingText.textContent = '正在上传文件...';
                if (loadingSubtext) loadingSubtext.textContent = fileName ? `上传: ${fileName}` : '请稍候';
                document.body.style.overflow = 'hidden';
            } else {
                this.loadingOverlay.style.display = 'none';
                document.body.style.overflow = '';
            }
        }
    }

    // ==================== 工具方法 ====================

    escapeHtml(text) {
        const div = document.createElement('div');
        div.textContent = text;
        return div.innerHTML;
    }
}

// CSS 动画
const style = document.createElement('style');
style.textContent = `
    @keyframes slideIn {
        from { transform: translateX(100%); opacity: 0; }
        to { transform: translateX(0); opacity: 1; }
    }
    @keyframes slideOut {
        from { transform: translateX(0); opacity: 1; }
        to { transform: translateX(100%); opacity: 0; }
    }
`;
document.head.appendChild(style);

document.addEventListener('DOMContentLoaded', () => {
    new SmartQAApp();
});
