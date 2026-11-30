local ReplicatedStorage = game:GetService("ReplicatedStorage")
local ReportRemote = ReplicatedStorage.Remotes.ReportBug
local Notify = ReplicatedStorage.Remotes.Notify
local lastUsed = {}

ReportRemote.OnServerEvent:Connect(function(player, text)
	if typeof(text) ~= "string" then
		return
	end
	if lastUsed[player] and os.clock() - lastUsed[player] < 10 then
		return
	end
	lastUsed[player] = os.clock()
	Notify:FireClient(player, "Thanks for the report")
end)
