local ReplicatedStorage = game:GetService("ReplicatedStorage")
local PaintRemote = ReplicatedStorage.Remotes.PaintPart
local lastUsed = {}

PaintRemote.OnServerEvent:Connect(function(player, part, color)
	if typeof(part) ~= "Instance" then
		return
	end
	if lastUsed[player] and os.clock() - lastUsed[player] < 0.5 then
		return
	end
	lastUsed[player] = os.clock()
	part.Color = Color3.new(1, 0, 0)
end)
