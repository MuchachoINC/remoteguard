local ReplicatedStorage = game:GetService("ReplicatedStorage")
local ReportRemote = ReplicatedStorage.Remotes.ReportBug
local QueryClient = ReplicatedStorage.Remotes.QuerySettings
local lastUsed = {}

ReportRemote.OnServerEvent:Connect(function(player, text)
	if typeof(text) ~= "string" then
		return
	end
	if lastUsed[player] and os.clock() - lastUsed[player] < 10 then
		return
	end
	lastUsed[player] = os.clock()
	local settings = QueryClient:InvokeClient(player)
	print(text, settings)
end)
