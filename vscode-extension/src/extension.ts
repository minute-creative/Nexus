import * as vscode from 'vscode';
import { NexusChatViewProvider } from './chatPanel';
import { checkConnection } from './apiClient';

let statusBarItem: vscode.StatusBarItem;
let chatProvider: NexusChatViewProvider;

export function activate(context: vscode.ExtensionContext) {
  statusBarItem = vscode.window.createStatusBarItem(vscode.StatusBarAlignment.Right, 100);
  statusBarItem.command = 'nexus.openChat';
  statusBarItem.text = '$(sparkle) Nexus';
  statusBarItem.tooltip = 'Open Nexus AI Chat';
  statusBarItem.show();
  context.subscriptions.push(statusBarItem);

  updateConnectionStatus();
  setInterval(updateConnectionStatus, 30_000);

  chatProvider = new NexusChatViewProvider(context.extensionUri);
  context.subscriptions.push(
    vscode.window.registerWebviewViewProvider(NexusChatViewProvider.viewType, chatProvider)
  );

  context.subscriptions.push(
    vscode.commands.registerCommand('nexus.openChat', () => {
      vscode.commands.executeCommand('nexusChatView.focus');
    }),

    vscode.commands.registerCommand('nexus.askAboutSelection', async () => {
      const selection = getSelectedText();
      if (!selection) return;
      const question = await vscode.window.showInputBox({ prompt: 'What do you want to ask about this code?' });
      if (!question) return;
      await chatProvider.sendMessage(`${question}\n\n\`\`\`\n${selection}\n\`\`\``);
    }),

    vscode.commands.registerCommand('nexus.explainCode', async () => {
      const selection = getSelectedText();
      if (!selection) return;
      await chatProvider.sendMessage(`Explain what this code does in plain English:\n\n\`\`\`\n${selection}\n\`\`\``);
    }),

    vscode.commands.registerCommand('nexus.fixError', async () => {
      const selection = getSelectedText();
      if (!selection) return;
      const error = await vscode.window.showInputBox({ prompt: 'Paste the error message here' });
      await chatProvider.sendMessage(
        `Fix this code. The error is:\n${error || '(no error provided)'}\n\nCode:\n\`\`\`\n${selection}\n\`\`\``
      );
    }),

    vscode.commands.registerCommand('nexus.generateDocs', async () => {
      const selection = getSelectedText();
      if (!selection) return;
      const lang = vscode.window.activeTextEditor?.document.languageId ?? '';
      await chatProvider.sendMessage(
        `Write clear documentation/docstring for this ${lang} code:\n\n\`\`\`${lang}\n${selection}\n\`\`\``
      );
    }),

    vscode.commands.registerCommand('nexus.refactor', async () => {
      const selection = getSelectedText();
      if (!selection) return;
      await chatProvider.sendMessage(
        `Refactor this code to be cleaner, more readable, and follow best practices. Show only the refactored code:\n\n\`\`\`\n${selection}\n\`\`\``
      );
    }),
  );
}

export function deactivate() {
  statusBarItem?.dispose();
}

function getSelectedText(): string | undefined {
  const editor = vscode.window.activeTextEditor;
  if (!editor) {
    vscode.window.showWarningMessage('Open a file and select some code first.');
    return undefined;
  }
  const text = editor.document.getText(editor.selection);
  if (!text.trim()) {
    vscode.window.showWarningMessage('Select some code first.');
    return undefined;
  }
  return text;
}

async function updateConnectionStatus() {
  const connected = await checkConnection();
  if (connected) {
    statusBarItem.text = '$(sparkle) Nexus';
    statusBarItem.tooltip = 'Nexus AI — Connected';
    statusBarItem.color = undefined;
  } else {
    statusBarItem.text = '$(sparkle) Nexus (offline)';
    statusBarItem.tooltip = 'Nexus AI — Not running. Open Nexus on your machine.';
    statusBarItem.color = new vscode.ThemeColor('statusBarItem.warningForeground');
  }
}
