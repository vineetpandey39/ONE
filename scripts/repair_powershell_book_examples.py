"""Targeted corrections to the existing 2026-11-30 manuscript, not a rewrite."""
from pathlib import Path

path = Path(r'C:\Users\pc\Documents\LAO\kdp-book-factory\output\20261130-133328-claude-code-kdp-book\book.md')
text = path.read_text(encoding='utf-8')
replacements = {
    '$server:': '${server}:',
    '-UserMayNotChangePassword $true -PasswordNeverExpires $true': '-UserMayNotChangePassword -PasswordNeverExpires',
    '-UserMayNotChangePassword $false': '-UserMayChangePassword $true',
    '`-UserMayNotChangePassword` and `-PasswordNeverExpires` settings to allow': '`-UserMayChangePassword` and `-PasswordNeverExpires` settings to allow',
    '(ConvertTo-SecureString "P@ssw0rd" -AsPlainText -Force)': '(Read-Host "Enter a unique password" -AsSecureString)',
    '(ConvertTo-SecureString "NewP@ssw0rd" -AsPlainText -Force)': '(Read-Host "Enter a new unique password" -AsSecureString)',
    '(ConvertTo-SecureString -AsPlainText "P@ssw0rd" -Force)': '(Read-Host "Enter a unique password" -AsSecureString)',
    'Get-NetUDPEndpoint [-LocalAddress <string>] [-LocalPort <int>] [-RemoteAddress <string>] [-RemotePort <int>]': 'Get-NetUDPEndpoint [-LocalAddress <string[]>] [-LocalPort <uint16[]>] [-OwningProcess <uint32[]>]',
    'Get-NetUDPEndpoint | Format-Table -Property LocalAddress, LocalPort, RemoteAddress, RemotePort': 'Get-NetUDPEndpoint | Format-Table -Property LocalAddress, LocalPort, OwningProcess',
    'Get-EventLog -LogName System -InstanceId 6005': "Get-WinEvent -FilterHashtable @{LogName='System'; Id=6005}",
    '$_.Source -eq "EventLog"': '$_.ProviderName -eq "EventLog"',
    'Select-Object TimeGenerated, EntryType, Source, InstanceId, Message': 'Select-Object TimeCreated, LevelDisplayName, ProviderName, Id, Message',
    'Get-EventLog -LogName System -EntryType Error | Where-Object { $_.TimeGenerated -gt (Get-Date).AddDays(-7) }': "Get-WinEvent -FilterHashtable @{LogName='System'; Level=2; StartTime=(Get-Date).AddDays(-7)}",
    '`Get-EventLog`': '`Get-WinEvent`',
    '**Get-EventLog**': '**Get-WinEvent**',
    '`#<FunctionName>` blocks': 'comment-based help blocks',
    'a `#<FunctionName>` block': 'a comment-based help block',
    'Get-Service -Name $ServiceName -ComputerName $ComputerName': 'Invoke-Command -ComputerName $ComputerName -ArgumentList $ServiceName -ScriptBlock { param($name) Get-Service -Name $name -ErrorAction Stop }',
    'Stop-Service -Name $ServiceName -ComputerName $ComputerName -Force': 'Invoke-Command -ComputerName $ComputerName -ArgumentList $ServiceName -ScriptBlock { param($name) Stop-Service -Name $name -Force -ErrorAction Stop }',
    'Stop-Service -Name $ServiceName -ComputerName $ComputerName': 'Invoke-Command -ComputerName $ComputerName -ArgumentList $ServiceName -ScriptBlock { param($name) Stop-Service -Name $name -ErrorAction Stop }',
    'Start-Service -Name $ServiceName -ComputerName $ComputerName': 'Invoke-Command -ComputerName $ComputerName -ArgumentList $ServiceName -ScriptBlock { param($name) Start-Service -Name $name -ErrorAction Stop }',
    'Get-Service -Name NonExistentService\n': 'Get-Service -Name NonExistentService -ErrorAction Stop\n',
    'It is executed whenever an error occurs, regardless of the error type.': 'It handles terminating errors in its scope; non-terminating errors must first be promoted with -ErrorAction Stop.',
    'However, it writes directly to the console and is not captured by the pipeline or redirection operators.': 'In modern PowerShell it writes to the information stream, which can be redirected with 6> or merged with 6>&1.',
    'These cmdlets write to the pipeline, allowing you to capture and redirect the output.': 'Write-Output writes to the success pipeline; Write-Information writes to stream 6. Choose the stream deliberately when capturing output.',
    "$password = -join (Get-Random -Count $length -InputObject $allChars)": "$password = -join (1..$length | ForEach-Object { $allChars[[System.Security.Cryptography.RandomNumberGenerator]::GetInt32($allChars.Length)] })",
}
for old, new in replacements.items():
    text = text.replace(old, new)
text = text.replace('    Write-Output "Service $ServiceName on $ComputerName is $(if ($service.Status -eq \'Running\') { \'Running\' } else { \'Not Running\' })"', '    $service.Status.ToString()')
text = text.replace("$status -eq 'Not Running'", "$status -ne 'Running'")
text = text.replace('2. **Using the Windows Credential Manager**:', '2. **Obtaining Credentials Interactively**:')
text = text.replace('PowerShell can also use the Windows Credential Manager to store and retrieve credentials securely.', 'Get-Credential prompts without putting a password in source code. Get-StoredCredential is not a built-in PowerShell command; it requires a separately installed and reviewed module.')
text = text.replace('$credential = Get-StoredCredential -Target "MyService"', '$credential = Get-Credential')
text = text.replace('- Use the Windows Credential Manager to store and retrieve credentials.', '- Obtain credentials interactively, or use an approved credential vault.')
# These headings describe the concrete SystemManagement module, not the earlier generic tree.
text = text.replace('**Create the Manifest File (`MyModule.psd1`)**', '**Create the Manifest File (`SystemManagement.psd1`)**')
text = text.replace('**Create the Script File (`MyModule.psm1`)**', '**Create the Script File (`SystemManagement.psm1`)**')
text = text.replace("       ModuleVersion = '1.0.0'", "       RootModule = 'SystemManagement.psm1'\n       ModuleVersion = '1.0.0'")
text = text.replace('Place your functions in a `.ps1` file within the module folder.', 'Place your functions in a `.psm1` file within the module folder.')
text = text.replace('# <title>', '# ').replace('</title>', '').replace('<title>', '')
text = text.replace('## <subtitle>', '## ').replace('</subtitle>', '')
path.write_text(text, encoding='utf-8')
print('Applied targeted source corrections; narrative and chapter structure preserved.')
