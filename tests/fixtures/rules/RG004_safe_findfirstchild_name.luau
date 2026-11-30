local ReplicatedStorage = game:GetService("ReplicatedStorage")
local ServerStorage = game:GetService("ServerStorage")
local GiveRemote = ReplicatedStorage.Remotes.GiveTool
local cooldown = {}

GiveRemote.OnServerEvent:Connect(function(player, toolName)
	if typeof(toolName) ~= "string" then
		return
	end
	if cooldown[player] and os.clock() - cooldown[player] < 2 then
		return
	end
	cooldown[player] = os.clock()
	local tool = ServerStorage.Tools:FindFirstChild(toolName)
	if tool then
		tool:Clone().Parent = player.Backpack
	end
end)
